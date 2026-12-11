from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class SupplierCreate(BaseModel):
    """Payload for creating a grocery supplier."""

    name: str = Field(min_length=1, max_length=150)
    contact_name: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=255)


class SupplierUpdate(BaseModel):
    """Payload for updating supplier contact details."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=255)


class SupplierPaymentRequest(BaseModel):
    """Payload for paying down a supplier's outstanding balance."""

    amount: Decimal = Field(gt=0)


class SupplierResponse(BaseModel):
    """Supplier representation with outstanding balance."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    name: str
    contact_name: str
    phone: str
    email: str
    outstanding_balance: Decimal
    purchase_count: int = 0
    created_at: datetime
