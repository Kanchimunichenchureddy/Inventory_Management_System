from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ExpenseCategoryCreate(BaseModel):
    """Payload for adding a custom expense category."""

    name: str = Field(min_length=1, max_length=80)


class ExpenseCategoryResponse(BaseModel):
    """Expense category record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    name: str
    is_seeded: bool


class ExpenseCreate(BaseModel):
    """Payload for recording a store operating expense."""

    title: str = Field(min_length=1, max_length=150)
    category: str = Field(default="Utilities", min_length=1, max_length=80)
    amount: Decimal = Field(gt=0)
    expense_date: date | None = None
    notes: str = Field(default="", max_length=500)


class ExpenseUpdate(BaseModel):
    """Payload for updating an existing store expense."""

    title: str | None = Field(default=None, min_length=1, max_length=150)
    category: str | None = Field(default=None, min_length=1, max_length=80)
    amount: Decimal | None = Field(default=None, gt=0)
    expense_date: date | None = None
    notes: str | None = Field(default=None, max_length=500)


class ExpenseResponse(BaseModel):
    """Expense record returned by API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    title: str
    category: str
    amount: Decimal
    expense_date: date
    notes: str
    receipt_filename: str | None = None
    has_receipt: bool = False
    created_at: datetime
