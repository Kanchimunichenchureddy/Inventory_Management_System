from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SaleItemCreate(BaseModel):
    """Line item input for creating a POS sale (prices are computed server-side)."""

    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0)


class SaleCreate(BaseModel):
    """Payload for recording a multi-item or single-item POS sale."""

    items: list[SaleItemCreate] = Field(default_factory=list)
    product_id: int | None = Field(default=None, gt=0)
    quantity: int | None = Field(default=None, gt=0)
    payment_method: str = Field(default="Cash", min_length=1, max_length=40)
    customer_name: str = Field(default="Walk-in", min_length=1, max_length=120)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def normalize_items(self) -> "SaleCreate":
        """Normalize single-item shortcut into items list and ensure at least 1 item."""
        if not self.items and self.product_id is not None and self.quantity is not None:
            self.items = [SaleItemCreate(product_id=self.product_id, quantity=self.quantity)]
        if not self.items:
            raise ValueError("Sale must include at least one item")
        return self


class SaleVoidRequest(BaseModel):
    """Payload for voiding a completed sale."""

    reason: str = Field(min_length=1, max_length=255)


class SaleItemResponse(BaseModel):
    """Line item snapshot returned in SaleResponse."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    product_name: str
    sku: str
    quantity: int
    unit_price: Decimal
    unit_cost: Decimal | None = None
    line_total: Decimal
    line_cost: Decimal | None = None


class SaleResponse(BaseModel):
    """POS Sale representation returned by API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    invoice_number: str
    idempotency_key: str | None
    subtotal_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    total_cost: Decimal | None = None
    payment_method: str
    customer_name: str
    status: str
    void_reason: str | None
    voided_at: datetime | None
    sold_at: datetime
    items: list[SaleItemResponse]
