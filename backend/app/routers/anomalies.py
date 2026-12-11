import math
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.permissions import Role
from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.anomaly import AnomalyAlert
from app.models.business import BusinessMember
from app.models.expense import Expense
from app.models.job import Notification
from app.models.sale import Sale
from app.routers.audit import record_audit
from app.schemas.anomaly import AnomalyAlertResponse, AnomalyDetectResponse

router = APIRouter(prefix="/anomalies", tags=["Anomalies"])

MIN_WARMUP_DAYS = 7
LOOKBACK_DAYS = 60
CHECK_RECENT_DAYS = 7


def _as_utc_date(dt: datetime) -> date:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).date()
    return dt.astimezone(timezone.utc).date()


def _robust_z(observed: float, baseline: list[float]) -> tuple[float, float]:
    """Return (robust_z_score, baseline_median) using Median + MAD."""
    med = statistics.median(baseline)
    deviations = [abs(x - med) for x in baseline]
    mad = statistics.median(deviations)

    if mad > 1e-9:
        scale = mad / 0.6745
    else:
        mean_val = sum(baseline) / len(baseline)
        variance = sum((x - mean_val) ** 2 for x in baseline) / len(baseline)
        std = math.sqrt(variance)
        scale = max(std, abs(med) * 0.1, 1.0)

    z_score = (observed - med) / scale
    return round(z_score, 2), round(med, 2)


def _severity_from_z(abs_z: float) -> str:
    if abs_z >= 6.0:
        return "critical"
    if abs_z >= 4.5:
        return "high"
    return "medium"


def _upsert_alert(
    db: Session,
    *,
    business_id: int,
    currency: str,
    anomaly_type: str,
    metric_date: date,
    observed: float,
    baseline_median: float,
    z_score: float,
    explanation: str,
) -> tuple[AnomalyAlert, bool]:
    """Insert or update an anomaly alert by (business_id, dedupe_key); returns (alert, is_new)."""
    dedupe_key = f"{anomaly_type}:{metric_date.isoformat()}"
    severity = _severity_from_z(abs(z_score))

    existing = (
        db.query(AnomalyAlert)
        .filter(
            AnomalyAlert.business_id == business_id,
            AnomalyAlert.dedupe_key == dedupe_key,
        )
        .first()
    )
    if existing is not None:
        existing.severity = severity
        existing.observed_value = round(observed, 2)
        existing.baseline_median = round(baseline_median, 2)
        existing.robust_z_score = z_score
        existing.explanation = explanation
        return existing, False

    alert = AnomalyAlert(
        business_id=business_id,
        dedupe_key=dedupe_key,
        anomaly_type=anomaly_type,
        metric_date=metric_date,
        severity=severity,
        observed_value=round(observed, 2),
        baseline_median=round(baseline_median, 2),
        robust_z_score=z_score,
        explanation=explanation,
        status="open",
    )
    db.add(alert)
    db.flush()

    recipients = (
        db.query(BusinessMember)
        .filter(
            BusinessMember.business_id == business_id,
            BusinessMember.role.in_([Role.OWNER.value, Role.MANAGER.value]),
        )
        .all()
    )
    for member in recipients:
        db.add(
            Notification(
                business_id=business_id,
                user_id=member.user_id,
                title=f"Anomaly Detected ({severity.upper()}): {anomaly_type.replace('_', ' ')}",
                message=f"[{currency}] {explanation}",
                channel="in_app",
            )
        )
    return alert, True


@router.post("/detect", response_model=AnomalyDetectResponse)
def detect_anomalies(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("anomalies:run")),
) -> AnomalyDetectResponse:
    """Run robust z-score anomaly detection on daily expenses and revenue."""
    today = datetime.now(timezone.utc).date()
    lookback_start = today - timedelta(days=LOOKBACK_DAYS - 1)
    check_start = today - timedelta(days=CHECK_RECENT_DAYS - 1)
    business_id = tenant.business.id
    currency = tenant.business.currency

    # 1. Assemble daily expense totals
    expenses = (
        db.query(Expense)
        .filter(Expense.business_id == business_id, Expense.expense_date >= lookback_start)
        .all()
    )
    daily_expenses: dict[date, float] = defaultdict(float)
    for exp in expenses:
        daily_expenses[exp.expense_date] += float(exp.amount)

    # 2. Assemble daily revenue totals
    sales = (
        db.query(Sale)
        .filter(Sale.business_id == business_id, Sale.status == "completed")
        .all()
    )
    daily_revenue: dict[date, float] = defaultdict(float)
    for sale in sales:
        s_date = _as_utc_date(sale.sold_at)
        if s_date >= lookback_start:
            daily_revenue[s_date] += float(sale.total_amount)

    detected_new = 0
    updated_existing = 0

    # Expense spike check
    exp_dates = sorted(daily_expenses.keys())
    warm_up_expenses = len(exp_dates) < MIN_WARMUP_DAYS + 1
    if not warm_up_expenses:
        for dt in exp_dates:
            if dt < check_start:
                continue
            baseline = [daily_expenses[d] for d in exp_dates if d < dt]
            if len(baseline) < MIN_WARMUP_DAYS:
                continue
            obs = daily_expenses[dt]
            z_score, med = _robust_z(obs, baseline)
            if z_score >= 3.0 and obs > med * 1.5:
                pct = ((obs - med) / med * 100) if med > 0 else 100.0
                explanation = (
                    f"Expense spike on {dt.isoformat()}: observed {currency} {obs:.2f} "
                    f"vs baseline median {currency} {med:.2f} (+{pct:.1f}%, robust z={z_score:.2f})."
                )
                _, is_new = _upsert_alert(
                    db,
                    business_id=business_id,
                    currency=currency,
                    anomaly_type="expense_spike",
                    metric_date=dt,
                    observed=obs,
                    baseline_median=med,
                    z_score=z_score,
                    explanation=explanation,
                )
                if is_new:
                    detected_new += 1
                else:
                    updated_existing += 1

    # Revenue drop check
    rev_dates = sorted(daily_revenue.keys())
    warm_up_revenue = len(rev_dates) < MIN_WARMUP_DAYS + 1
    if not warm_up_revenue:
        for dt in rev_dates:
            if dt < check_start:
                continue
            baseline = [daily_revenue[d] for d in rev_dates if d < dt]
            if len(baseline) < MIN_WARMUP_DAYS:
                continue
            obs = daily_revenue[dt]
            z_score, med = _robust_z(obs, baseline)
            if med > 0 and z_score <= -2.5 and obs < med * 0.55:
                pct = ((obs - med) / med) * 100
                explanation = (
                    f"Revenue drop on {dt.isoformat()}: observed {currency} {obs:.2f} "
                    f"vs baseline median {currency} {med:.2f} ({pct:.1f}%, robust z={z_score:.2f})."
                )
                _, is_new = _upsert_alert(
                    db,
                    business_id=business_id,
                    currency=currency,
                    anomaly_type="revenue_drop",
                    metric_date=dt,
                    observed=obs,
                    baseline_median=med,
                    z_score=z_score,
                    explanation=explanation,
                )
                if is_new:
                    detected_new += 1
                else:
                    updated_existing += 1

    db.commit()

    alerts = (
        db.query(AnomalyAlert)
        .filter(AnomalyAlert.business_id == business_id)
        .order_by(AnomalyAlert.metric_date.desc(), AnomalyAlert.id.desc())
        .all()
    )
    return AnomalyDetectResponse(
        warm_up_expenses=warm_up_expenses,
        warm_up_revenue=warm_up_revenue,
        detected_new=detected_new,
        updated_existing=updated_existing,
        alerts=[AnomalyAlertResponse.model_validate(a) for a in alerts],
    )


@router.get("/", response_model=list[AnomalyAlertResponse])
def list_anomalies(
    status_filter: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("anomalies:read")),
) -> list[AnomalyAlert]:
    """List detected anomalies for the active business."""
    query = db.query(AnomalyAlert).filter(AnomalyAlert.business_id == tenant.business.id)
    if status_filter.strip() and status_filter.strip() != "all":
        query = query.filter(AnomalyAlert.status == status_filter.strip())
    return query.order_by(AnomalyAlert.metric_date.desc(), AnomalyAlert.id.desc()).all()


@router.post("/{anomaly_id}/acknowledge", response_model=AnomalyAlertResponse)
def acknowledge_anomaly(
    anomaly_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("anomalies:ack")),
) -> AnomalyAlert:
    """Acknowledge an open anomaly alert."""
    alert = (
        db.query(AnomalyAlert)
        .filter(
            AnomalyAlert.id == anomaly_id,
            AnomalyAlert.business_id == tenant.business.id,
        )
        .first()
    )
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anomaly not found")

    if alert.status != "acknowledged":
        old_status = alert.status
        alert.status = "acknowledged"
        alert.acknowledged_by = tenant.user.id
        alert.acknowledged_at = datetime.now(timezone.utc)
        record_audit(
            db,
            business_id=tenant.business.id,
            user=tenant.user,
            action="anomaly.acknowledge",
            entity_type="anomaly_alert",
            entity_id=alert.id,
            before={"status": old_status},
            after={"status": "acknowledged", "dedupe_key": alert.dedupe_key},
        )
        db.commit()
        db.refresh(alert)
    return alert
