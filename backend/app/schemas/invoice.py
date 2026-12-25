from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ExtractedInvoiceItem(BaseModel):
    """Structured OCR line item with confidence and low-confidence flag."""

    product_id: int | None = None
    raw_name: str
    sku: str | None = None
    selling_price: float | None = Field(default=None, ge=0)
    category: str | None = None
    unit: str | None = None
    quantity: int = Field(ge=1)
    unit_cost: float = Field(ge=0)
    line_total: float = Field(ge=0)
    confidence: float = Field(ge=0.0, le=1.0)
    low_confidence: bool = False


class InvoiceUploadResponse(BaseModel):
    """Invoice OCR extraction state and review payload."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    filename: str
    content_type: str
    file_size_bytes: int
    status: str
    error_message: str | None
    supplier_name: str | None
    matched_supplier_id: int | None
    invoice_number: str | None
    invoice_date: str | None
    subtotal: float | None
    tax_amount: float | None
    total_amount: float | None
    overall_confidence: float | None
    reconciliation_ok: bool
    reconciliation_note: str
    items: list[ExtractedInvoiceItem] = Field(default_factory=list)
    confirmed_purchase_ids: list[int] = Field(default_factory=list)
    raw_preview: str | None = None
    created_at: datetime
    updated_at: datetime


class InvoiceRetryRequest(BaseModel):
    """Optional override text when retrying a failed OCR extraction."""

    override_text: str | None = None


class InvoiceConfirmItem(BaseModel):
    """Human-verified line item converted into a draft Purchase (existing or new pending product)."""

    product_id: int | None = Field(default=None, gt=0)
    raw_name: str = ""
    sku: str | None = Field(default=None, max_length=64)
    selling_price: Decimal | None = Field(default=None, ge=0)
    category: str = Field(default="General", min_length=1, max_length=80)
    unit: str = Field(default="pcs", min_length=1, max_length=32)
    barcode: str | None = Field(default=None, max_length=64)
    low_stock_threshold: int = Field(default=10, ge=0)
    quantity: int = Field(gt=0)
    unit_cost: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def validate_new_product_fields(self) -> "InvoiceConfirmItem":
        if self.product_id is None:
            if not self.raw_name.strip():
                raise ValueError("Product name is required for new line items")
            if not (self.sku or "").strip():
                raise ValueError("SKU is required for new line items")
            if self.selling_price is None:
                raise ValueError("Selling price is required for new line items")
        return self


class InvoiceConfirmRequest(BaseModel):
    """Human review confirmation creating draft purchase orders."""

    supplier_id: int | None = Field(default=None, gt=0)
    supplier_name: str = Field(default="", max_length=150)
    is_paid: bool = False
    items: list[InvoiceConfirmItem] = Field(min_length=1)
