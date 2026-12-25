import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import has_permission
from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.expense import Expense
from app.models.product import Product
from app.models.sale import Sale
from app.schemas.analytics import (
    AnalyticsReportResponse,
    CategoryMixItem,
    PnlBreakdown,
    ProductPerformanceItem,
    SalesHeatmapCell,
    StockValuationSummary,
)

router = APIRouter(prefix="/analytics", tags=["Analytics"])
CENT = Decimal("0.01")
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _q2(val: Decimal) -> Decimal:
    return val.quantize(CENT, rounding=ROUND_HALF_UP)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _build_report(
    db: Session,
    tenant: TenantContext,
    days: int,
    preset: str,
) -> AnalyticsReportResponse:
    can_view_margin = has_permission(tenant.role, "analytics:read_margin")
    if preset == "high_margin" and not can_view_margin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Margin analytics are restricted to owners and managers",
        )

    end_date = datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=days - 1)
    business_id = tenant.business.id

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

    period_sales = [
        s for s in sales if start_date <= _as_utc(s.sold_at).date() <= end_date
    ]

    units_by_prod: dict[int, int] = defaultdict(int)
    rev_by_prod: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    cogs_by_prod: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    heatmap_counts: dict[tuple[int, int], int] = defaultdict(int)
    heatmap_rev: dict[tuple[int, int], Decimal] = defaultdict(lambda: Decimal("0.00"))

    total_revenue = Decimal("0.00")
    total_cogs = Decimal("0.00")

    for sale in period_sales:
        dt = _as_utc(sale.sold_at)
        key = (dt.weekday(), dt.hour)
        heatmap_counts[key] += 1
        sale_rev = _q2(Decimal(str(sale.total_amount)))
        heatmap_rev[key] = _q2(heatmap_rev[key] + sale_rev)
        total_revenue = _q2(total_revenue + sale_rev)
        total_cogs = _q2(total_cogs + _q2(Decimal(str(sale.total_cost))))

        for item in sale.items:
            units_by_prod[item.product_id] += item.quantity
            rev_by_prod[item.product_id] = _q2(
                rev_by_prod[item.product_id] + _q2(Decimal(str(item.line_total)))
            )
            cogs_by_prod[item.product_id] = _q2(
                cogs_by_prod[item.product_id] + _q2(Decimal(str(item.line_cost)))
            )

    all_items: list[ProductPerformanceItem] = []
    dead_stock_items: list[ProductPerformanceItem] = []
    cat_units: dict[str, int] = defaultdict(int)
    cat_rev: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    total_units_sold = 0

    total_stock_units = 0
    total_cost_value = Decimal("0.00")
    total_retail_value = Decimal("0.00")

    for prod in products:
        sold = units_by_prod.get(prod.id, 0)
        is_dead = prod.stock_quantity > 0 and sold == 0
        total_units_sold += sold
        cat_units[prod.category] += sold

        p_rev = rev_by_prod.get(prod.id, Decimal("0.00"))
        p_cogs = cogs_by_prod.get(prod.id, Decimal("0.00"))
        p_margin = _q2(p_rev - p_cogs)
        margin_pct = (
            round(float((p_margin / p_rev) * Decimal("100")), 1)
            if p_rev > Decimal("0.00")
            else 0.0
        )

        cat_rev[prod.category] = _q2(cat_rev[prod.category] + p_rev)

        stock_cost = _q2(Decimal(prod.stock_quantity) * Decimal(str(prod.cost_price)))
        stock_retail = _q2(Decimal(prod.stock_quantity) * Decimal(str(prod.selling_price)))
        total_stock_units += prod.stock_quantity
        total_cost_value = _q2(total_cost_value + stock_cost)
        total_retail_value = _q2(total_retail_value + stock_retail)

        perf_item = ProductPerformanceItem(
            product_id=prod.id,
            name=prod.name,
            sku=prod.sku,
            category=prod.category,
            units_sold=sold,
            revenue=p_rev if can_view_margin else None,
            cogs=p_cogs if can_view_margin else None,
            gross_margin=p_margin if can_view_margin else None,
            margin_pct=margin_pct if can_view_margin else None,
            current_stock=prod.stock_quantity,
            stock_cost_value=stock_cost if can_view_margin else None,
            stock_retail_value=stock_retail if can_view_margin else None,
            is_dead_stock=is_dead,
        )
        all_items.append(perf_item)
        if is_dead:
            dead_stock_items.append(perf_item)

    if preset == "dead_stock":
        filtered_perf = list(dead_stock_items)
    elif preset == "top_sellers":
        filtered_perf = sorted(all_items, key=lambda x: x.units_sold, reverse=True)
    elif preset == "high_margin":
        filtered_perf = sorted(
            all_items,
            key=lambda x: x.gross_margin if x.gross_margin is not None else Decimal("0.00"),
            reverse=True,
        )
    else:
        filtered_perf = sorted(all_items, key=lambda x: x.units_sold, reverse=True)

    category_mix: list[CategoryMixItem] = []
    for cat_name, u_count in sorted(cat_units.items(), key=lambda kv: kv[1], reverse=True):
        share = round((u_count / total_units_sold) * 100, 1) if total_units_sold > 0 else 0.0
        category_mix.append(
            CategoryMixItem(
                category=cat_name,
                units_sold=u_count,
                revenue=cat_rev[cat_name] if can_view_margin else None,
                share_pct=share,
            )
        )

    pnl: PnlBreakdown | None = None
    if can_view_margin:
        expenses = (
            db.query(Expense)
            .filter(
                Expense.business_id == business_id,
                Expense.expense_date >= start_date,
                Expense.expense_date <= end_date,
            )
            .all()
        )
        exp_by_cat: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
        total_expenses = Decimal("0.00")
        for exp in expenses:
            amt = _q2(Decimal(str(exp.amount)))
            exp_by_cat[exp.category] = _q2(exp_by_cat[exp.category] + amt)
            total_expenses = _q2(total_expenses + amt)

        gross_profit = _q2(total_revenue - total_cogs)
        gross_margin_pct = (
            round(float((gross_profit / total_revenue) * Decimal("100")), 1)
            if total_revenue > Decimal("0.00")
            else 0.0
        )
        pnl = PnlBreakdown(
            revenue=total_revenue,
            cogs=total_cogs,
            gross_profit=gross_profit,
            gross_margin_pct=gross_margin_pct,
            expenses_by_category=dict(exp_by_cat),
            total_expenses=total_expenses,
            net_profit=_q2(gross_profit - total_expenses),
        )

    stock_valuation = StockValuationSummary(
        total_units=total_stock_units,
        total_cost_value=total_cost_value if can_view_margin else None,
        total_retail_value=total_retail_value if can_view_margin else None,
        potential_margin=_q2(total_retail_value - total_cost_value) if can_view_margin else None,
        dead_stock_count=len(dead_stock_items),
    )

    sales_heatmap = [
        SalesHeatmapCell(
            weekday=WEEKDAYS[wd],
            hour=hr,
            sales_count=count,
            revenue=heatmap_rev[(wd, hr)] if can_view_margin else None,
        )
        for (wd, hr), count in sorted(heatmap_counts.items())
    ]

    return AnalyticsReportResponse(
        days=days,
        start_date=start_date,
        end_date=end_date,
        preset=preset,
        currency=tenant.business.currency,
        pnl=pnl,
        stock_valuation=stock_valuation,
        product_performance=filtered_perf,
        dead_stock_items=dead_stock_items,
        category_mix=category_mix,
        sales_heatmap=sales_heatmap,
    )


@router.get("/report", response_model=AnalyticsReportResponse)
def get_analytics_report(
    days: int = Query(default=30, ge=1, le=365),
    preset: str = Query(default="all"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("analytics:read_ops")),
) -> AnalyticsReportResponse:
    """Return product performance, category mix, P&L, valuation & sales heatmap."""
    return _build_report(db, tenant, days=days, preset=preset)


@router.get("/export")
def export_analytics_csv(
    days: int = Query(default=30, ge=1, le=365),
    preset: str = Query(default="all"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("analytics:read_ops")),
) -> StreamingResponse:
    """Export analytics product performance as CSV (margin columns omitted for staff)."""
    report = _build_report(db, tenant, days=days, preset=preset)
    can_view_margin = has_permission(tenant.role, "analytics:read_margin")

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    headers = ["sku", "name", "category", "units_sold", "current_stock", "is_dead_stock"]
    if can_view_margin:
        headers.extend(["revenue", "cogs", "gross_margin", "margin_pct", "stock_cost_value"])
    writer.writerow(headers)

    for item in report.product_performance:
        row = [
            item.sku,
            item.name,
            item.category,
            item.units_sold,
            item.current_stock,
            item.is_dead_stock,
        ]
        if can_view_margin:
            row.extend([
                f"{item.revenue:.2f}" if item.revenue is not None else "",
                f"{item.cogs:.2f}" if item.cogs is not None else "",
                f"{item.gross_margin:.2f}" if item.gross_margin is not None else "",
                item.margin_pct if item.margin_pct is not None else "",
                f"{item.stock_cost_value:.2f}" if item.stock_cost_value is not None else "",
            ])
        writer.writerow(row)

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="analytics_{preset}_{days}d.csv"'},
    )
