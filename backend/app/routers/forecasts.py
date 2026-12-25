import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.forecast import ForecastExclusion, ForecastPoint, ForecastRun
from app.models.product import Product
from app.models.sale import Sale
from app.routers.audit import record_audit
from app.schemas.forecast import (
    ForecastAccuracyResponse,
    ForecastExclusionResponse,
    ForecastPointResponse,
    ForecastRunRequest,
    ForecastRunResponse,
)

router = APIRouter(prefix="/forecasts", tags=["Forecasts"])

MIN_HISTORY_DAYS = 14
MIN_ACTIVE_DAYS = 5
LOOKBACK_DAYS = 180


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _predict_series(
    daily_series: list[tuple[date, float]],
    target_dates: list[date],
) -> tuple[list[tuple[float, float, float, float]], float]:
    """
    Fit weekday-seasonal trailing average + damped slope on daily_series.
    Returns ([(pred, lower, upper, baseline), ...], residual_std).
    """
    if not daily_series:
        return [(0.0, 0.0, 0.0, 0.0) for _ in target_dates], 0.0

    values = [v for _, v in daily_series]
    recent = values[-28:] if len(values) >= 28 else values
    recent_mean = sum(recent) / len(recent)
    baseline_7d = sum(values[-7:]) / min(7, len(values))

    # Weekday seasonal multipliers
    by_weekday: dict[int, list[float]] = defaultdict(list)
    for dt, val in daily_series[-90:]:
        by_weekday[dt.weekday()].append(val)

    weekday_factor: dict[int, float] = {}
    for wd in range(7):
        if by_weekday[wd] and recent_mean > 0:
            raw_factor = (sum(by_weekday[wd]) / len(by_weekday[wd])) / recent_mean
            weekday_factor[wd] = max(0.5, min(1.8, raw_factor))
        else:
            weekday_factor[wd] = 1.0

    # Simple damped trend over the last 28 days
    n = len(recent)
    slope = 0.0
    if n >= 7:
        x_mean = (n - 1) / 2.0
        denom = sum((i - x_mean) ** 2 for i in range(n))
        if denom > 0:
            numer = sum((i - x_mean) * (recent[i] - recent_mean) for i in range(n))
            slope = max(-0.25, min(0.25, numer / denom)) * 0.5

    # In-sample residual standard deviation for 80% prediction interval
    residuals: list[float] = []
    for dt, val in daily_series[-28:]:
        fitted = max(0.0, recent_mean * weekday_factor[dt.weekday()])
        residuals.append(val - fitted)
    sigma = math.sqrt(sum(r * r for r in residuals) / max(1, len(residuals)))

    base_level = 0.65 * baseline_7d + 0.35 * recent_mean
    outputs: list[tuple[float, float, float, float]] = []
    for step, tgt in enumerate(target_dates, start=1):
        trend_level = max(0.0, base_level + slope * step)
        pred = round(max(0.0, trend_level * weekday_factor[tgt.weekday()]), 2)
        half_width = round(1.28 * sigma * math.sqrt(1 + step * 0.05), 2)
        lower = round(max(0.0, pred - half_width), 2)
        upper = round(pred + half_width, 2)
        baseline = round(max(0.0, baseline_7d), 2)
        outputs.append((pred, lower, upper, baseline))

    return outputs, sigma


def _is_run_stale(db: Session, run: ForecastRun) -> bool:
    now = datetime.now(timezone.utc)
    if now - _as_utc(run.created_at) > timedelta(hours=24):
        return True
    latest_sale = (
        db.query(Sale)
        .filter(Sale.business_id == run.business_id, Sale.status == "completed")
        .order_by(Sale.sold_at.desc())
        .first()
    )
    if latest_sale is not None and _as_utc(latest_sale.sold_at) > _as_utc(run.created_at):
        return True
    return False


def _to_run_response(db: Session, run: ForecastRun) -> ForecastRunResponse:
    return ForecastRunResponse(
        id=run.id,
        business_id=run.business_id,
        horizon_days=run.horizon_days,
        model_name=run.model_name,
        baseline_name=run.baseline_name,
        wape=run.wape,
        baseline_wape=run.baseline_wape,
        eligible_products=run.eligible_products,
        insufficient_data_count=run.insufficient_data_count,
        is_stale=_is_run_stale(db, run),
        status=run.status,
        created_at=run.created_at,
        points=[
            ForecastPointResponse(
                product_id=p.product_id,
                product_name=p.product.name if p.product else f"#{p.product_id}",
                sku=p.product.sku if p.product else "",
                forecast_date=p.forecast_date,
                predicted_qty=p.predicted_qty,
                lower_bound=p.lower_bound,
                upper_bound=p.upper_bound,
                baseline_qty=p.baseline_qty,
            )
            for p in run.points
        ],
        exclusions=[ForecastExclusionResponse.model_validate(e) for e in run.exclusions],
    )


def execute_forecast_run(
    db: Session,
    *,
    business_id: int,
    user_id: int,
    horizon_days: int = 7,
) -> ForecastRun:
    """Assemble daily sales, enforce sufficiency gates, backtest WAPE, and save forecast."""
    today = datetime.now(timezone.utc).date()
    window_start = today - timedelta(days=LOOKBACK_DAYS - 1)

    products = (
        db.query(Product)
        .filter(
            Product.business_id == business_id,
            Product.is_archived.is_(False),
            Product.is_pending_receipt.is_(False),
        )
        .order_by(Product.name.asc())
        .all()
    )
    sales = (
        db.query(Sale)
        .options(joinedload(Sale.items))
        .filter(Sale.business_id == business_id, Sale.status == "completed")
        .all()
    )

    daily_qty: dict[int, dict[date, float]] = defaultdict(lambda: defaultdict(float))
    first_sale_date: dict[int, date] = {}

    for sale in sales:
        s_date = _as_utc(sale.sold_at).date()
        if s_date < window_start:
            continue
        for item in sale.items:
            daily_qty[item.product_id][s_date] += float(item.quantity)
            if item.product_id not in first_sale_date or s_date < first_sale_date[item.product_id]:
                first_sale_date[item.product_id] = s_date

    target_dates = [today + timedelta(days=i) for i in range(1, horizon_days + 1)]
    points: list[ForecastPoint] = []
    exclusions: list[ForecastExclusion] = []

    model_abs_err = 0.0
    baseline_abs_err = 0.0
    total_actual_backtest = 0.0
    eligible_count = 0

    for prod in products:
        prod_map = daily_qty.get(prod.id, {})
        non_zero_days = sum(1 for v in prod_map.values() if v > 0)
        start_dt = first_sale_date.get(prod.id)
        history_days = (today - start_dt).days + 1 if start_dt is not None else 0

        if history_days < MIN_HISTORY_DAYS or non_zero_days < MIN_ACTIVE_DAYS:
            exclusions.append(
                ForecastExclusion(
                    product_id=prod.id,
                    product_name=prod.name,
                    sku=prod.sku,
                    history_days=history_days,
                    non_zero_days=non_zero_days,
                    reason=(
                        f"Insufficient sales history ({history_days}d span, {non_zero_days} active day(s); "
                        f"requires >= {MIN_HISTORY_DAYS}d and >= {MIN_ACTIVE_DAYS} active days)"
                    ),
                )
            )
            continue

        eligible_count += 1
        series: list[tuple[date, float]] = []
        cursor = start_dt
        assert cursor is not None
        while cursor <= today:
            series.append((cursor, prod_map.get(cursor, 0.0)))
            cursor += timedelta(days=1)

        # Walk-forward backtest on last holdout window
        holdout = 7 if len(series) >= 21 else 3
        train_series = series[:-holdout]
        test_series = series[-holdout:]
        test_dates = [d for d, _ in test_series]
        bt_preds, _ = _predict_series(train_series, test_dates)
        for (_, actual), (pred, _, _, base_pred) in zip(test_series, bt_preds):
            model_abs_err += abs(actual - pred)
            baseline_abs_err += abs(actual - base_pred)
            total_actual_backtest += actual

        # Full forecast for next horizon_days
        future_preds, _ = _predict_series(series, target_dates)
        for tgt_dt, (pred, low, high, base_pred) in zip(target_dates, future_preds):
            points.append(
                ForecastPoint(
                    business_id=business_id,
                    product_id=prod.id,
                    forecast_date=tgt_dt,
                    predicted_qty=pred,
                    lower_bound=low,
                    upper_bound=high,
                    baseline_qty=base_pred,
                )
            )

    wape = (
        round((model_abs_err / total_actual_backtest) * 100, 2)
        if total_actual_backtest > 0
        else None
    )
    baseline_wape = (
        round((baseline_abs_err / total_actual_backtest) * 100, 2)
        if total_actual_backtest > 0
        else None
    )

    run = ForecastRun(
        business_id=business_id,
        user_id=user_id,
        horizon_days=horizon_days,
        model_name="seasonal_trend_v1",
        baseline_name="naive_7d_avg",
        wape=wape,
        baseline_wape=baseline_wape,
        eligible_products=eligible_count,
        insufficient_data_count=len(exclusions),
        status="completed",
        points=points,
        exclusions=exclusions,
    )
    db.add(run)
    db.flush()
    return run


@router.post("/run", response_model=ForecastRunResponse, status_code=201)
def trigger_forecast(
    payload: ForecastRunRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("forecasts:run")),
) -> ForecastRunResponse:
    """Run demand forecasting with sufficiency gates, backtest WAPE, and intervals."""
    run = execute_forecast_run(
        db,
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        horizon_days=payload.horizon_days,
    )
    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="forecast.run",
        entity_type="forecast_run",
        entity_id=run.id,
        before=None,
        after={
            "horizon_days": run.horizon_days,
            "eligible_products": run.eligible_products,
            "wape": run.wape,
        },
    )
    db.commit()
    loaded = (
        db.query(ForecastRun)
        .options(
            joinedload(ForecastRun.points).joinedload(ForecastPoint.product),
            joinedload(ForecastRun.exclusions),
        )
        .filter(ForecastRun.id == run.id)
        .first()
    )
    assert loaded is not None
    return _to_run_response(db, loaded)


@router.get("/latest", response_model=ForecastRunResponse | None)
def get_latest_forecast(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("forecasts:read")),
) -> ForecastRunResponse | None:
    """Return the most recent demand forecast run for the active business."""
    run = (
        db.query(ForecastRun)
        .options(
            joinedload(ForecastRun.points).joinedload(ForecastPoint.product),
            joinedload(ForecastRun.exclusions),
        )
        .filter(ForecastRun.business_id == tenant.business.id)
        .order_by(ForecastRun.id.desc())
        .first()
    )
    if run is None:
        return None
    return _to_run_response(db, run)


@router.get("/accuracy", response_model=ForecastAccuracyResponse)
def get_forecast_accuracy(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("forecasts:read")),
) -> ForecastAccuracyResponse:
    """Return honest WAPE comparison between model and naive baseline."""
    run = (
        db.query(ForecastRun)
        .filter(ForecastRun.business_id == tenant.business.id)
        .order_by(ForecastRun.id.desc())
        .first()
    )
    if run is None:
        return ForecastAccuracyResponse(
            latest_run_id=None,
            model_name="seasonal_trend_v1",
            model_wape=None,
            baseline_name="naive_7d_avg",
            baseline_wape=None,
            beats_baseline=None,
            created_at=None,
        )

    beats = (
        run.wape <= run.baseline_wape
        if run.wape is not None and run.baseline_wape is not None
        else None
    )
    return ForecastAccuracyResponse(
        latest_run_id=run.id,
        model_name=run.model_name,
        model_wape=run.wape,
        baseline_name=run.baseline_name,
        baseline_wape=run.baseline_wape,
        beats_baseline=beats,
        created_at=run.created_at,
    )
