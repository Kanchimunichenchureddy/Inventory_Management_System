from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class ProductPerformanceItem(BaseModel):
    """Per-product performance metrics (margin/cost redacted for staff)."""

    product_id: int
    name: str
    sku: str
    category: str
    units_sold: int
    revenue: Decimal | None = None
    cogs: Decimal | None = None
    gross_margin: Decimal | None = None
    margin_pct: float | None = None
    current_stock: int
    stock_cost_value: Decimal | None = None
    stock_retail_value: Decimal | None = None
    is_dead_stock: bool


class CategoryMixItem(BaseModel):
    """Category sales volume and revenue mix."""

    category: str
    units_sold: int
    revenue: Decimal | None = None
    share_pct: float


class PnlBreakdown(BaseModel):
    """Profit & Loss breakdown (owner/manager only)."""

    revenue: Decimal
    cogs: Decimal
    gross_profit: Decimal
    gross_margin_pct: float | None
    expenses_by_category: dict[str, Decimal]
    total_expenses: Decimal
    net_profit: Decimal


class StockValuationSummary(BaseModel):
    """Inventory valuation summary (cost/margin redacted for staff)."""

    total_units: int
    total_cost_value: Decimal | None = None
    total_retail_value: Decimal | None = None
    potential_margin: Decimal | None = None
    dead_stock_count: int


class SalesHeatmapCell(BaseModel):
    """Sales activity bucket by weekday and hour."""

    weekday: str
    hour: int
    sales_count: int
    revenue: Decimal | None = None


class AnalyticsReportResponse(BaseModel):
    """Complete analytics payload for product performance, P&L, valuation & heatmap."""

    days: int
    start_date: date
    end_date: date
    preset: str
    currency: str
    pnl: PnlBreakdown | None = None
    stock_valuation: StockValuationSummary
    product_performance: list[ProductPerformanceItem]
    dead_stock_items: list[ProductPerformanceItem]
    category_mix: list[CategoryMixItem]
    sales_heatmap: list[SalesHeatmapCell]
