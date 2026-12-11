from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.supplier import Supplier
from app.schemas.supplier import (
    SupplierCreate,
    SupplierPaymentRequest,
    SupplierResponse,
    SupplierUpdate,
)

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])
CENT = Decimal("0.01")


def _to_supplier_response(supplier: Supplier) -> SupplierResponse:
    return SupplierResponse(
        id=supplier.id,
        business_id=supplier.business_id,
        user_id=supplier.user_id,
        name=supplier.name,
        contact_name=supplier.contact_name,
        phone=supplier.phone,
        email=supplier.email,
        outstanding_balance=Decimal(str(supplier.outstanding_balance)).quantize(
            CENT, rounding=ROUND_HALF_UP
        ),
        purchase_count=len(supplier.purchases),
        created_at=supplier.created_at,
    )


@router.get("/", response_model=list[SupplierResponse])
def list_suppliers(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("suppliers:read")),
) -> list[SupplierResponse]:
    """List all suppliers belonging to the active business."""
    suppliers = (
        db.query(Supplier)
        .options(joinedload(Supplier.purchases))
        .filter(Supplier.business_id == tenant.business.id)
        .order_by(Supplier.name.asc())
        .all()
    )
    return [_to_supplier_response(s) for s in suppliers]


@router.get("/{supplier_id}", response_model=SupplierResponse)
def get_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("suppliers:read")),
) -> SupplierResponse:
    """Return supplier detail including outstanding payable balance."""
    supplier = (
        db.query(Supplier)
        .options(joinedload(Supplier.purchases))
        .filter(Supplier.id == supplier_id, Supplier.business_id == tenant.business.id)
        .first()
    )
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")
    return _to_supplier_response(supplier)


@router.post("/", response_model=SupplierResponse, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("suppliers:write")),
) -> SupplierResponse:
    """Create a new supplier scoped to the active business."""
    name = payload.name.strip()
    existing = (
        db.query(Supplier)
        .filter(Supplier.business_id == tenant.business.id, Supplier.name == name)
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Supplier '{name}' already exists in this store",
        )

    supplier = Supplier(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        name=name,
        contact_name=payload.contact_name.strip(),
        phone=payload.phone.strip(),
        email=payload.email.strip(),
        outstanding_balance=Decimal("0.00"),
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return _to_supplier_response(supplier)


@router.put("/{supplier_id}", response_model=SupplierResponse)
def update_supplier(
    supplier_id: int,
    payload: SupplierUpdate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("suppliers:write")),
) -> SupplierResponse:
    """Update supplier details."""
    supplier = (
        db.query(Supplier)
        .options(joinedload(Supplier.purchases))
        .filter(Supplier.id == supplier_id, Supplier.business_id == tenant.business.id)
        .first()
    )
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(supplier, field, value.strip() if isinstance(value, str) else value)

    db.commit()
    db.refresh(supplier)
    return _to_supplier_response(supplier)


@router.post("/{supplier_id}/pay", response_model=SupplierResponse)
def pay_supplier(
    supplier_id: int,
    payload: SupplierPaymentRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("suppliers:write")),
) -> SupplierResponse:
    """Record a payment reducing the supplier's outstanding balance."""
    supplier = (
        db.query(Supplier)
        .options(joinedload(Supplier.purchases))
        .filter(Supplier.id == supplier_id, Supplier.business_id == tenant.business.id)
        .first()
    )
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")

    current_balance = Decimal(str(supplier.outstanding_balance)).quantize(
        CENT, rounding=ROUND_HALF_UP
    )
    payment = payload.amount.quantize(CENT, rounding=ROUND_HALF_UP)
    if payment > current_balance:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Payment (${payment}) exceeds outstanding balance (${current_balance})",
        )

    supplier.outstanding_balance = (current_balance - payment).quantize(
        CENT, rounding=ROUND_HALF_UP
    )
    db.commit()
    db.refresh(supplier)
    return _to_supplier_response(supplier)


@router.delete("/{supplier_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("suppliers:write")),
) -> None:
    """Delete a supplier if it has no linked purchases."""
    supplier = (
        db.query(Supplier)
        .options(joinedload(Supplier.purchases))
        .filter(Supplier.id == supplier_id, Supplier.business_id == tenant.business.id)
        .first()
    )
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")
    if supplier.purchases:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete a supplier with purchase history",
        )

    db.delete(supplier)
    db.commit()
