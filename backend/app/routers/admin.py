from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.metrics import metrics_store
from app.database import get_db
from app.dependencies.auth import require_platform_admin
from app.models.admin import SupportAccessGrant
from app.models.business import Business, BusinessMember
from app.models.forecast import ForecastRun
from app.models.job import JobRun
from app.models.product import Product
from app.models.sale import Sale
from app.models.user import User
from app.routers.audit import record_audit
from app.schemas.admin import (
    AdminBusinessRow,
    AdminForecastSummary,
    AdminOverviewResponse,
    SupportAccessCreate,
    SupportAccessResponse,
)

router = APIRouter(tags=["Admin & Observability"])


@router.get("/metrics")
def prometheus_metrics(db: Session = Depends(get_db)) -> Response:
    """Prometheus text-format metrics endpoint (requests, 5xx errors, latency, queue depth)."""
    total_reqs, err_5xx, error_rate_pct, avg_ms = metrics_store.snapshot()
    queue_depth = (
        db.query(JobRun)
        .filter(JobRun.status.in_(["queued", "retrying"]))
        .count()
    )
    dead_letter_depth = (
        db.query(JobRun)
        .filter(JobRun.status == "dead_letter")
        .count()
    )

    lines = [
        "# HELP http_requests_total Total HTTP requests processed",
        "# TYPE http_requests_total counter",
        f"http_requests_total {total_reqs}",
        "# HELP http_errors_5xx_total Total HTTP 5xx server errors",
        "# TYPE http_errors_5xx_total counter",
        f"http_errors_5xx_total {err_5xx}",
        "# HELP http_error_rate_pct Percentage of requests returning 5xx",
        "# TYPE http_error_rate_pct gauge",
        f"http_error_rate_pct {error_rate_pct}",
        "# HELP http_request_avg_duration_ms Average HTTP request latency in ms",
        "# TYPE http_request_avg_duration_ms gauge",
        f"http_request_avg_duration_ms {avg_ms}",
        "# HELP job_queue_depth Active queued/retrying background jobs",
        "# TYPE job_queue_depth gauge",
        f"job_queue_depth {queue_depth}",
        "# HELP job_dead_letter_total Dead-lettered background jobs requiring retry",
        "# TYPE job_dead_letter_total gauge",
        f"job_dead_letter_total {dead_letter_depth}",
    ]
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


@router.get("/admin/overview", response_model=AdminOverviewResponse)
def get_admin_overview(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_platform_admin),
) -> AdminOverviewResponse:
    """Platform-wide tenant, job queue, model run, telemetry, and support grant overview."""
    _, _, error_rate_pct, avg_ms = metrics_store.snapshot()

    businesses = db.query(Business).order_by(Business.id.desc()).all()
    total_users = db.query(User).count()
    total_sales = db.query(Sale).count()
    active_jobs = db.query(JobRun).filter(JobRun.status.in_(["queued", "retrying"])).count()
    dead_letter_jobs = db.query(JobRun).filter(JobRun.status == "dead_letter").count()

    biz_rows: list[AdminBusinessRow] = []
    biz_name_map: dict[int, str] = {}
    for biz in businesses:
        biz_name_map[biz.id] = biz.name
        biz_rows.append(
            AdminBusinessRow(
                id=biz.id,
                name=biz.name,
                slug=biz.slug,
                currency=biz.currency,
                owner_id=biz.owner_id,
                members_count=db.query(BusinessMember).filter(BusinessMember.business_id == biz.id).count(),
                products_count=db.query(Product).filter(Product.business_id == biz.id, Product.is_pending_receipt.is_(False)).count(),
                sales_count=db.query(Sale).filter(Sale.business_id == biz.id).count(),
                created_at=biz.created_at,
            )
        )

    runs = db.query(ForecastRun).order_by(ForecastRun.id.desc()).limit(10).all()
    recent_models = [
        AdminForecastSummary(
            id=r.id,
            business_id=r.business_id,
            model_name=r.model_name,
            wape=r.wape,
            baseline_wape=r.baseline_wape,
            eligible_products=r.eligible_products,
            created_at=r.created_at,
        )
        for r in runs
    ]

    grants = db.query(SupportAccessGrant).order_by(SupportAccessGrant.id.desc()).limit(20).all()
    support_grants = [
        SupportAccessResponse(
            id=g.id,
            admin_user_id=g.admin_user_id,
            business_id=g.business_id,
            business_name=biz_name_map.get(g.business_id, f"Business #{g.business_id}"),
            reason=g.reason,
            expires_at=g.expires_at,
            revoked_at=g.revoked_at,
            created_at=g.created_at,
        )
        for g in grants
    ]

    return AdminOverviewResponse(
        total_businesses=len(businesses),
        total_users=total_users,
        total_sales=total_sales,
        active_jobs_queue_depth=active_jobs,
        dead_letter_jobs=dead_letter_jobs,
        error_rate_pct=error_rate_pct,
        avg_latency_ms=avg_ms,
        businesses=biz_rows,
        recent_models=recent_models,
        support_grants=support_grants,
    )


@router.post("/admin/support-access", response_model=SupportAccessResponse, status_code=201)
def grant_support_access(
    payload: SupportAccessCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_platform_admin),
) -> SupportAccessResponse:
    """Grant time-bounded, reason-required, audited support access to a tenant."""
    business = db.query(Business).filter(Business.id == payload.business_id).first()
    if business is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")

    expires_at = datetime.now(timezone.utc) + timedelta(minutes=payload.duration_minutes)
    grant = SupportAccessGrant(
        admin_user_id=admin.id,
        business_id=business.id,
        reason=payload.reason.strip(),
        expires_at=expires_at,
    )
    db.add(grant)
    db.flush()

    record_audit(
        db,
        business_id=business.id,
        user=admin,
        action="support_access.grant",
        entity_type="support_access_grant",
        entity_id=grant.id,
        before=None,
        after={
            "admin_email": admin.email,
            "reason": grant.reason,
            "expires_at": expires_at.isoformat(),
        },
    )
    db.commit()
    db.refresh(grant)

    return SupportAccessResponse(
        id=grant.id,
        admin_user_id=grant.admin_user_id,
        business_id=grant.business_id,
        business_name=business.name,
        reason=grant.reason,
        expires_at=grant.expires_at,
        revoked_at=grant.revoked_at,
        created_at=grant.created_at,
    )


@router.post("/admin/support-access/{grant_id}/revoke", response_model=SupportAccessResponse)
def revoke_support_access(
    grant_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_platform_admin),
) -> SupportAccessResponse:
    """Revoke an active support access grant immediately and audit it."""
    grant = db.query(SupportAccessGrant).filter(SupportAccessGrant.id == grant_id).first()
    if grant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grant not found")

    if grant.revoked_at is None:
        grant.revoked_at = datetime.now(timezone.utc)
        record_audit(
            db,
            business_id=grant.business_id,
            user=admin,
            action="support_access.revoke",
            entity_type="support_access_grant",
            entity_id=grant.id,
            before={"revoked_at": None},
            after={"revoked_at": grant.revoked_at.isoformat()},
        )
        db.commit()
        db.refresh(grant)

    biz = db.query(Business).filter(Business.id == grant.business_id).first()
    return SupportAccessResponse(
        id=grant.id,
        admin_user_id=grant.admin_user_id,
        business_id=grant.business_id,
        business_name=biz.name if biz else f"Business #{grant.business_id}",
        reason=grant.reason,
        expires_at=grant.expires_at,
        revoked_at=grant.revoked_at,
        created_at=grant.created_at,
    )
