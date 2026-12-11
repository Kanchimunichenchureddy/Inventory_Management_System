import uuid
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.expense import Expense, ExpenseCategory
from app.routers.audit import record_audit
from app.routers.dashboard import invalidate_dashboard_cache
from app.schemas.expense import (
    ExpenseCategoryCreate,
    ExpenseCategoryResponse,
    ExpenseCreate,
    ExpenseResponse,
    ExpenseUpdate,
)

router = APIRouter(prefix="/expenses", tags=["Expenses"])

CENT = Decimal("0.01")
SEEDED_EXPENSE_CATEGORIES = [
    "Utilities",
    "Rent",
    "Staff",
    "Packaging",
    "Transport",
    "Maintenance",
    "Marketing",
    "Supplies",
]
ALLOWED_RECEIPT_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
MAX_RECEIPT_BYTES = 5 * 1024 * 1024
UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "uploads" / "receipts"


def _ensure_seeded_categories(db: Session, business_id: int) -> list[ExpenseCategory]:
    """Seed standard grocery store expense categories once per business."""
    existing = (
        db.query(ExpenseCategory)
        .filter(ExpenseCategory.business_id == business_id)
        .order_by(ExpenseCategory.name.asc())
        .all()
    )
    if existing:
        return existing

    created = [
        ExpenseCategory(business_id=business_id, name=name, is_seeded=True)
        for name in SEEDED_EXPENSE_CATEGORIES
    ]
    db.add_all(created)
    db.commit()
    return (
        db.query(ExpenseCategory)
        .filter(ExpenseCategory.business_id == business_id)
        .order_by(ExpenseCategory.name.asc())
        .all()
    )


def _to_expense_response(expense: Expense) -> ExpenseResponse:
    return ExpenseResponse(
        id=expense.id,
        business_id=expense.business_id,
        user_id=expense.user_id,
        title=expense.title,
        category=expense.category,
        amount=Decimal(str(expense.amount)).quantize(CENT, rounding=ROUND_HALF_UP),
        expense_date=expense.expense_date,
        notes=expense.notes,
        receipt_filename=expense.receipt_filename,
        has_receipt=bool(expense.receipt_filename),
        created_at=expense.created_at,
    )


@router.get("/categories", response_model=list[ExpenseCategoryResponse])
def list_expense_categories(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("expenses:read")),
) -> list[ExpenseCategory]:
    """Return seeded + custom expense categories for the active business."""
    return _ensure_seeded_categories(db, tenant.business.id)


@router.post(
    "/categories",
    response_model=ExpenseCategoryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_expense_category(
    payload: ExpenseCategoryCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("expenses:write")),
) -> ExpenseCategory:
    """Create a custom expense category for the active business."""
    _ensure_seeded_categories(db, tenant.business.id)
    name = payload.name.strip()
    dup = (
        db.query(ExpenseCategory)
        .filter(ExpenseCategory.business_id == tenant.business.id, ExpenseCategory.name == name)
        .first()
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Expense category '{name}' already exists",
        )

    cat = ExpenseCategory(business_id=tenant.business.id, name=name, is_seeded=False)
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat


@router.get("/", response_model=list[ExpenseResponse])
def list_expenses(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    category: str = Query(default=""),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("expenses:read")),
) -> list[ExpenseResponse]:
    """List store operating expenses with optional date range and category filters."""
    query = db.query(Expense).filter(Expense.business_id == tenant.business.id)
    if start_date is not None:
        query = query.filter(Expense.expense_date >= start_date)
    if end_date is not None:
        query = query.filter(Expense.expense_date <= end_date)
    if category.strip():
        query = query.filter(Expense.category == category.strip())

    rows = query.order_by(Expense.expense_date.desc(), Expense.id.desc()).all()
    return [_to_expense_response(row) for row in rows]


@router.post("/", response_model=ExpenseResponse, status_code=status.HTTP_201_CREATED)
def create_expense(
    payload: ExpenseCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("expenses:write")),
) -> ExpenseResponse:
    """Record a new store operating expense."""
    expense = Expense(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        title=payload.title.strip(),
        category=payload.category.strip(),
        amount=payload.amount.quantize(CENT, rounding=ROUND_HALF_UP),
        expense_date=payload.expense_date or date.today(),
        notes=payload.notes.strip(),
    )
    db.add(expense)
    db.flush()
    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="expense.create",
        entity_type="expense",
        entity_id=expense.id,
        before=None,
        after={"title": expense.title, "category": expense.category, "amount": str(expense.amount)},
    )
    db.commit()
    db.refresh(expense)
    invalidate_dashboard_cache(tenant.business.id)
    return _to_expense_response(expense)


@router.post("/{expense_id}/receipt", response_model=ExpenseResponse)
async def upload_expense_receipt(
    expense_id: int,
    request: Request,
    x_filename: str = Header(default="receipt.png", alias="X-Filename"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("expenses:write")),
) -> ExpenseResponse:
    """Upload and attach a receipt image or PDF to an expense."""
    expense = (
        db.query(Expense)
        .filter(Expense.id == expense_id, Expense.business_id == tenant.business.id)
        .first()
    )
    if expense is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")

    ext = Path(x_filename).suffix.lower()
    if ext not in ALLOWED_RECEIPT_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported receipt type. Allowed: .png, .jpg, .jpeg, .webp, .pdf",
        )

    content = await request.body()
    if len(content) == 0 or len(content) > MAX_RECEIPT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Receipt file must be non-empty and under 5 MB",
        )

    business_dir = UPLOAD_ROOT / str(tenant.business.id)
    business_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"exp_{expense.id}_{uuid.uuid4().hex[:10]}{ext}"
    (business_dir / stored_name).write_bytes(content)

    expense.receipt_filename = stored_name
    db.commit()
    db.refresh(expense)
    return _to_expense_response(expense)


@router.get("/{expense_id}/receipt")
def download_expense_receipt(
    expense_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("expenses:read")),
) -> FileResponse:
    """Download an expense receipt (scoped to the active business)."""
    expense = (
        db.query(Expense)
        .filter(Expense.id == expense_id, Expense.business_id == tenant.business.id)
        .first()
    )
    if expense is None or not expense.receipt_filename:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt not found")

    path = UPLOAD_ROOT / str(tenant.business.id) / Path(expense.receipt_filename).name
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt file missing")

    return FileResponse(path, filename=expense.receipt_filename)


@router.put("/{expense_id}", response_model=ExpenseResponse)
def update_expense(
    expense_id: int,
    payload: ExpenseUpdate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("expenses:write")),
) -> ExpenseResponse:
    """Update an existing store expense owned by the active business."""
    expense = (
        db.query(Expense)
        .filter(
            Expense.id == expense_id,
            Expense.business_id == tenant.business.id,
        )
        .first()
    )
    if expense is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if field == "amount" and value is not None:
            setattr(expense, field, value.quantize(CENT, rounding=ROUND_HALF_UP))
        elif isinstance(value, str):
            setattr(expense, field, value.strip())
        else:
            setattr(expense, field, value)

    db.commit()
    db.refresh(expense)
    invalidate_dashboard_cache(tenant.business.id)
    return _to_expense_response(expense)


@router.delete("/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(
    expense_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("expenses:write")),
) -> None:
    """Delete a store expense owned by the active business."""
    expense = (
        db.query(Expense)
        .filter(
            Expense.id == expense_id,
            Expense.business_id == tenant.business.id,
        )
        .first()
    )
    if expense is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")

    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="expense.delete",
        entity_type="expense",
        entity_id=expense.id,
        before={"title": expense.title, "amount": str(expense.amount)},
        after=None,
    )
    db.delete(expense)
    db.commit()
    invalidate_dashboard_cache(tenant.business.id)
