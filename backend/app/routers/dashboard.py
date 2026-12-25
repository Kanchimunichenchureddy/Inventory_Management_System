import logging
import os
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.dashboard import DashboardTarget
from app.models.expense import Expense
from app.models.product import Product
from app.models.purchase import Purchase
from app.models.sale import Sale
from app.models.supplier import Supplier
from app.schemas.dashboard import (
    DailyTrendPoint,
    DashboardSummaryResponse,
    DashboardTargetUpdate,
)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
logger = logging.getLogger("shopsight.dashboard")

CENT = Decimal("0.01")
CACHE_TTL_SECONDS = 60

# Optional Redis backend with automatic in-memory 60s TTL cache fallback
_memory_cache: dict[str, tuple[float, str]] = {}
_redis_client = None
_redis_url = os.getenv("REDIS_URL")
if _redis_url:
    try:
        import redis

        _redis_client = redis.Redis.from_url(_redis_url, decode_responses=True, socket_timeout=0.5)
        _redis_client.ping()
    except Exception:
        _redis_client = None


def _q2(val: Decimal) -> Decimal:
    return val.quantize(CENT, rounding=ROUND_HALF_UP)


def _as_utc_date(dt: datetime) -> date:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).date()
    return dt.astimezone(timezone.utc).date()


def _cache_get(key: str) -> str | None:
    if _redis_client is not None:
        try:
            return _redis_client.get(key)
        except Exception:
            pass
    entry = _memory_cache.get(key)
    if entry is None:
        return None
    expires_at, payload = entry
    if time.monotonic() >= expires_at:
        _memory_cache.pop(key, None)
        return None
    return payload


def _cache_set(key: str, payload: str) -> None:
    if _redis_client is not None:
        try:
            _redis_client.setex(key, CACHE_TTL_SECONDS, payload)
            return
        except Exception:
            pass
    _memory_cache[key] = (time.monotonic() + CACHE_TTL_SECONDS, payload)


def invalidate_dashboard_cache(business_id: int) -> None:
    """Clear cached dashboard summaries for a business after a write mutation."""
    prefix = f"dashboard:{business_id}:"
    for key in [k for k in _memory_cache if k.startswith(prefix)]:
        _memory_cache.pop(key, None)
    if _redis_client is not None:
        try:
            for key in _redis_client.scan_iter(match=f"{prefix}*"):
                _redis_client.delete(key)
        except Exception:
            pass


def _pct_delta(current: Decimal, previous: Decimal) -> float | None:
    if previous == Decimal("0.00"):
        return None
    pct = ((current - previous) / previous) * Decimal("100")
    return float(pct.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    days: int = Query(default=30, ge=1, le=365),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("dashboard:read")),
) -> DashboardSummaryResponse:
    """Return dashboard KPIs, period deltas, and daily trend chart (60s TTL cached)."""
    resolved_end = end_date or datetime.now(timezone.utc).date()
    resolved_start = start_date or (resolved_end - timedelta(days=days - 1))
    if resolved_start > resolved_end:
        resolved_start = resolved_end

    cache_key = f"dashboard:{tenant.business.id}:{resolved_start.isoformat()}:{resolved_end.isoformat()}"
    cached_json = _cache_get(cache_key)
    if cached_json is not None:
        logger.info("dashboard cache HIT key=%s", cache_key)
        cached = DashboardSummaryResponse.model_validate_json(cached_json)
        cached.cache_hit = True
        return cached

    logger.info("dashboard cache MISS key=%s", cache_key)

    window_days = (resolved_end - resolved_start).days + 1
    prev_end = resolved_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=window_days - 1)

    business_id = tenant.business.id

    sales = (
        db.query(Sale)
        .filter(Sale.business_id == business_id, Sale.status == "completed")
        .all()
    )
    purchases = (
        db.query(Purchase)
        .filter(Purchase.business_id == business_id, Purchase.status == "received")
        .all()
    )
    expenses = db.query(Expense).filter(Expense.business_id == business_id).all()

    revenue = Decimal("0.00")
    cogs = Decimal("0.00")
    sales_count = 0
    prev_revenue = Decimal("0.00")

    daily_rev: dict[date, Decimal] = defaultdict(lambda: Decimal("0.00"))
    daily_pur: dict[date, Decimal] = defaultdict(lambda: Decimal("0.00"))
    daily_exp: dict[date, Decimal] = defaultdict(lambda: Decimal("0.00"))

    for sale in sales:
        s_date = _as_utc_date(sale.sold_at)
        amt = _q2(Decimal(str(sale.total_amount)))
        cost = _q2(Decimal(str(sale.total_cost)))
        if resolved_start <= s_date <= resolved_end:
            revenue = _q2(revenue + amt)
            cogs = _q2(cogs + cost)
            sales_count += 1
            daily_rev[s_date] = _q2(daily_rev[s_date] + amt)
        elif prev_start <= s_date <= prev_end:
            prev_revenue = _q2(prev_revenue + amt)

    purchases_total = Decimal("0.00")
    for purchase in purchases:
        p_date = _as_utc_date(purchase.received_at or purchase.purchased_at)
        amt = _q2(Decimal(str(purchase.total_cost)))
        if resolved_start <= p_date <= resolved_end:
            purchases_total = _q2(purchases_total + amt)
            daily_pur[p_date] = _q2(daily_pur[p_date] + amt)

    expenses_total = Decimal("0.00")
    prev_expenses = Decimal("0.00")
    for expense in expenses:
        e_date = expense.expense_date
        amt = _q2(Decimal(str(expense.amount)))
        if resolved_start <= e_date <= resolved_end:
            expenses_total = _q2(expenses_total + amt)
            daily_exp[e_date] = _q2(daily_exp[e_date] + amt)
        elif prev_start <= e_date <= prev_end:
            prev_expenses = _q2(prev_expenses + amt)

    gross_profit = _q2(revenue - cogs)
    net_cash_flow = _q2(revenue - purchases_total - expenses_total)

    low_stock_count = (
        db.query(Product)
        .filter(
            Product.business_id == business_id,
            Product.is_archived.is_(False),
            Product.is_pending_receipt.is_(False),
            Product.stock_quantity <= Product.low_stock_threshold,
        )
        .count()
    )
    suppliers = db.query(Supplier).filter(Supplier.business_id == business_id).all()
    outstanding_payables = _q2(
        sum((Decimal(str(s.outstanding_balance)) for s in suppliers), Decimal("0.00"))
    )

    target_row = (
        db.query(DashboardTarget)
        .filter(DashboardTarget.business_id == business_id)
        .first()
    )
    monthly_target = (
        _q2(Decimal(str(target_row.monthly_revenue_target)))
        if target_row
        else Decimal("10000.00")
    )

    daily_trend: list[DailyTrendPoint] = []
    cursor = resolved_start
    while cursor <= resolved_end:
        d_rev = daily_rev[cursor]
        d_pur = daily_pur[cursor]
        d_exp = daily_exp[cursor]
        daily_trend.append(
            DailyTrendPoint(
                date=cursor,
                revenue=d_rev,
                purchases=d_pur,
                expenses=d_exp,
                net_cash_flow=_q2(d_rev - d_pur - d_exp),
            )
        )
        cursor += timedelta(days=1)

    summary = DashboardSummaryResponse(
        start_date=resolved_start,
        end_date=resolved_end,
        currency=tenant.business.currency,
        revenue=revenue,
        cogs=cogs,
        gross_profit=gross_profit,
        purchases_total=purchases_total,
        expenses_total=expenses_total,
        net_cash_flow=net_cash_flow,
        revenue_delta_pct=_pct_delta(revenue, prev_revenue),
        expenses_delta_pct=_pct_delta(expenses_total, prev_expenses),
        sales_count=sales_count,
        low_stock_count=low_stock_count,
        outstanding_payables=outstanding_payables,
        monthly_revenue_target=monthly_target,
        cache_hit=False,
        daily_trend=daily_trend,
    )
    _cache_set(cache_key, summary.model_dump_json())
    return summary


@router.put("/target", response_model=dict[str, Decimal])
def update_revenue_target(
    payload: DashboardTargetUpdate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("business:update_settings")),
) -> dict[str, Decimal]:
    """Update the store's monthly revenue target."""
    row = (
        db.query(DashboardTarget)
        .filter(DashboardTarget.business_id == tenant.business.id)
        .first()
    )
    val = _q2(payload.monthly_revenue_target)
    if row is None:
        row = DashboardTarget(business_id=tenant.business.id, monthly_revenue_target=val)
        db.add(row)
    else:
        row.monthly_revenue_target = val
    db.commit()
    invalidate_dashboard_cache(tenant.business.id)
    return {"monthly_revenue_target": val}
