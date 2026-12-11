from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class DailyTrendPoint(BaseModel):
    """Single day bucket for the dashboard revenue vs. spend chart."""

    date: date
    revenue: Decimal
    purchases: Decimal
    expenses: Decimal
    net_cash_flow: Decimal


class DashboardTargetUpdate(BaseModel):
    """Payload for updating a store's monthly revenue target."""

    monthly_revenue_target: Decimal = Field(gt=0)


class DashboardSummaryResponse(BaseModel):
    """Dashboard KPI summary, deltas, trend series, and cache status."""

    start_date: date
    end_date: date
    currency: str
    revenue: Decimal
    cogs: Decimal
    gross_profit: Decimal
    purchases_total: Decimal
    expenses_total: Decimal
    net_cash_flow: Decimal
    revenue_delta_pct: float | None
    expenses_delta_pct: float | None
    sales_count: int
    low_stock_count: int
    outstanding_payables: Decimal
    monthly_revenue_target: Decimal
    cache_hit: bool = False
    daily_trend: list[DailyTrendPoint]
