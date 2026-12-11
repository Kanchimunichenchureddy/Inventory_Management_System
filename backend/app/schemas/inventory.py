from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class StockLevelResponse(BaseModel):
    """Live stock balance view for a product."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    product_id: int
    product_name: str
    sku: str
    unit: str
    low_stock_threshold: int
    quantity_on_hand: int
    is_low_stock: bool
    updated_at: datetime


class StockMovementResponse(BaseModel):
    """Append-only inventory ledger entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    product_id: int
    product_name: str | None = None
    user_id: int
    movement_type: str
    quantity_delta: int
    balance_after: int
    reference_type: str
    reference_id: int | None
    reason: str
    created_at: datetime


class StockAdjustmentCreate(BaseModel):
    """Payload for a manual stock count adjustment (positive or negative delta)."""

    product_id: int = Field(gt=0)
    quantity_delta: int
    reason: str = Field(min_length=1, max_length=255)


class ReconciliationItem(BaseModel):
    """Per-product reconciliation check comparing cached balance vs. ledger sum."""

    product_id: int
    name: str
    sku: str
    cached_balance: int
    ledger_sum: int
    product_stock: int
    drift: int


class ReconciliationReport(BaseModel):
    """Result of running the inventory reconciliation job across a business."""

    checked_products: int
    drifts_found: int
    items: list[ReconciliationItem]
