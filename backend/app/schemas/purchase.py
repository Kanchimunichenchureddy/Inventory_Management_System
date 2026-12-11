from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PurchaseCreate(BaseModel):
    """Payload for creating a supplier purchase (draft by default or immediate receive)."""

    product_id: int = Field(gt=0)
    supplier_id: int | None = Field(default=None, gt=0)
    supplier_name: str = Field(default="", max_length=150)
    quantity: int = Field(gt=0)
    unit_cost: Decimal = Field(ge=0)
    is_paid: bool = False
    receive_immediately: bool = False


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
