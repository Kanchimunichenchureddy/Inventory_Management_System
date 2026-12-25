from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class NewProductForPurchase(BaseModel):
    """Inline product specification created in pending-receipt state until the PO is received."""

    name: str = Field(min_length=1, max_length=150)
    sku: str = Field(min_length=1, max_length=64)
    selling_price: Decimal = Field(ge=0)
    category: str = Field(default="General", min_length=1, max_length=80)
    unit: str = Field(default="pcs", min_length=1, max_length=32)
    barcode: str | None = Field(default=None, max_length=64)
    low_stock_threshold: int = Field(default=10, ge=0)


class PurchaseCreate(BaseModel):
    """Payload for creating a supplier purchase (existing product_id or inline new_product)."""

    product_id: int | None = Field(default=None, gt=0)
    new_product: NewProductForPurchase | None = None
    supplier_id: int | None = Field(default=None, gt=0)
    supplier_name: str = Field(default="", max_length=150)
    quantity: int = Field(gt=0)
    unit_cost: Decimal = Field(ge=0)
    is_paid: bool = False
    receive_immediately: bool = False

    @model_validator(mode="after")
    def validate_product_target(self) -> "PurchaseCreate":
        if (self.product_id is None) == (self.new_product is None):
            raise ValueError("Provide either product_id or new_product (not both)")
        return self


class PurchaseUpdate(BaseModel):
    """Payload for updating metadata on a draft purchase."""

    supplier_name: str | None = Field(default=None, min_length=1, max_length=150)
    quantity: int | None = Field(default=None, gt=0)
    unit_cost: Decimal | None = Field(default=None, ge=0)
    is_paid: bool | None = None


class PurchaseResponse(BaseModel):
    """Supplier purchase record returned by API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    product_id: int
    product_name: str | None = None
    product_sku: str | None = None
    product_is_pending: bool = False
    supplier_id: int | None
    supplier_name: str
    quantity: int
    unit_cost: Decimal
    total_cost: Decimal
    previous_avg_cost: Decimal | None
    new_avg_cost: Decimal | None
    costs_changed: bool = False
    status: str
    is_paid: bool
    received_at: datetime | None
    cancelled_at: datetime | None
    purchased_at: datetime
