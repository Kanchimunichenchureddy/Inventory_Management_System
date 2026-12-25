from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ProductCreate(BaseModel):
    """Payload for creating a grocery product."""

    name: str = Field(min_length=1, max_length=150)
    sku: str = Field(min_length=1, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    category_id: int | None = None
    category: str = Field(default="General", min_length=1, max_length=80)
    unit: str = Field(default="pcs", min_length=1, max_length=32)
    cost_price: float = Field(ge=0)
    selling_price: float = Field(ge=0)
    stock_quantity: int = Field(default=0, ge=0)
    low_stock_threshold: int = Field(default=10, ge=0)
    expiry_date: date | None = None


class ProductUpdate(BaseModel):
    """Payload for updating an existing grocery product."""

    name: str | None = Field(default=None, min_length=1, max_length=150)
    sku: str | None = Field(default=None, min_length=1, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    category_id: int | None = None
    category: str | None = Field(default=None, min_length=1, max_length=80)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    cost_price: float | None = Field(default=None, ge=0)
    selling_price: float | None = Field(default=None, ge=0)
    stock_quantity: int | None = Field(default=None, ge=0)
    low_stock_threshold: int | None = Field(default=None, ge=0)
    expiry_date: date | None = None
    is_archived: bool | None = None


class ProductResponse(BaseModel):
    """Grocery product representation returned by API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    user_id: int
    category_id: int | None
    name: str
    sku: str
    barcode: str | None
    category: str
    unit: str
    cost_price: float
    selling_price: float
    stock_quantity: int
    low_stock_threshold: int
    expiry_date: date | None
    is_archived: bool
    is_pending_receipt: bool = False
    created_at: datetime


class ProductPageResponse(BaseModel):
    """Paginated product catalog response for filtering & table UI."""

    items: list[ProductResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ProductImportRequest(BaseModel):
    """CSV import payload with optional dry-run validation mode."""

    csv_content: str = Field(min_length=1)
    dry_run: bool = True


class ProductImportRowError(BaseModel):
    """Validation error for a single CSV row during import."""

    row: int
    sku: str
    error: str


class ProductImportReport(BaseModel):
    """Result summary for dry-run or committed CSV product import."""

    dry_run: bool
    total_rows: int
    valid_rows: int
    created_count: int
    skipped_count: int
    errors: list[ProductImportRowError]
