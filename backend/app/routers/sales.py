import csv
import io
import threading
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import has_permission
from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.product import Product
from app.models.sale import InvoiceSequence, Sale, SaleItem
from app.routers.audit import record_audit
from app.routers.dashboard import invalidate_dashboard_cache
from app.routers.inventory import apply_stock_movement
from app.schemas.sale import SaleCreate, SaleItemResponse, SaleResponse, SaleVoidRequest

router = APIRouter(prefix="/sales", tags=["Sales"])

CENT = Decimal("0.01")
_sequence_lock = threading.Lock()


def _q2(value: Decimal) -> Decimal:
    """Round a Decimal to 2 decimal places using ROUND_HALF_UP."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _allocate_invoice_number(db: Session, business_id: int) -> str:
    """Atomically allocate the next sequential invoice number across MySQL and SQLite."""
    with _sequence_lock:
        dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
        query = db.query(InvoiceSequence).filter(InvoiceSequence.business_id == business_id)
        seq = (query.with_for_update() if dialect != "sqlite" else query).first()
        if seq is None:
            try:
                with db.begin_nested():
                    db.add(InvoiceSequence(business_id=business_id, next_number=1))
                    db.flush()
            except IntegrityError:
                pass
            seq = (query.with_for_update() if dialect != "sqlite" else query).one()

        allocated = int(seq.next_number)
        seq.next_number = allocated + 1
        db.flush()
        return f"INV-{allocated:06d}"


def _to_sale_response(sale: Sale, include_cost: bool) -> SaleResponse:
    """Map a Sale ORM object to SaleResponse, redacting cost snapshots for staff."""
    return SaleResponse(
        id=sale.id,
        business_id=sale.business_id,
        user_id=sale.user_id,
        invoice_number=sale.invoice_number,
        idempotency_key=sale.idempotency_key,
        subtotal_amount=Decimal(str(sale.subtotal_amount)),
        tax_rate=Decimal(str(sale.tax_rate)),
        tax_amount=Decimal(str(sale.tax_amount)),
        total_amount=Decimal(str(sale.total_amount)),
        total_cost=Decimal(str(sale.total_cost)) if include_cost else None,
        payment_method=sale.payment_method,
        customer_name=sale.customer_name,
        status=sale.status,
        void_reason=sale.void_reason,
        voided_at=sale.voided_at,
        sold_at=sale.sold_at,
        items=[
            SaleItemResponse(
                id=item.id,
                product_id=item.product_id,
                product_name=item.product_name,
                sku=item.sku,
                quantity=item.quantity,
                unit_price=Decimal(str(item.unit_price)),
                unit_cost=Decimal(str(item.unit_cost)) if include_cost else None,
                line_total=Decimal(str(item.line_total)),
                line_cost=Decimal(str(item.line_cost)) if include_cost else None,
            )
            for item in sale.items
        ],
    )


@router.get("/", response_model=list[SaleResponse])
def list_sales(
    status_filter: str = Query(default="", alias="status"),
    search: str = Query(default=""),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("sales:read")),
) -> list[SaleResponse]:
    """List POS sales belonging to the active business with optional filters."""
    include_cost = has_permission(tenant.role, "ai:read_finance")
    query = (
        db.query(Sale)
        .options(joinedload(Sale.items))
        .filter(Sale.business_id == tenant.business.id)
    )
    if status_filter.strip():
        query = query.filter(Sale.status == status_filter.strip())
    if search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Sale.invoice_number.ilike(pattern),
                Sale.customer_name.ilike(pattern),
            )
        )

    sales = query.order_by(Sale.id.desc()).all()
    return [_to_sale_response(sale, include_cost) for sale in sales]


@router.get("/export")
def export_sales_csv(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("sales:read")),
) -> StreamingResponse:
    """Export business sales history as a downloadable CSV."""
    include_cost = has_permission(tenant.role, "ai:read_finance")
    sales = (
        db.query(Sale)
        .options(joinedload(Sale.items))
        .filter(Sale.business_id == tenant.business.id)
        .order_by(Sale.id.desc())
        .all()
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    headers = [
        "invoice_number",
        "sold_at",
        "customer_name",
        "payment_method",
        "status",
        "subtotal_amount",
        "tax_amount",
        "total_amount",
    ]
    if include_cost:
        headers.append("total_cost")
    headers.append("items")
    writer.writerow(headers)

    for sale in sales:
        items_summary = "; ".join(f"{i.product_name} x{i.quantity}" for i in sale.items)
        row = [
            sale.invoice_number,
            sale.sold_at.isoformat(),
            sale.customer_name,
            sale.payment_method,
            sale.status,
            f"{Decimal(str(sale.subtotal_amount)):.2f}",
            f"{Decimal(str(sale.tax_amount)):.2f}",
            f"{Decimal(str(sale.total_amount)):.2f}",
        ]
        if include_cost:
            row.append(f"{Decimal(str(sale.total_cost)):.2f}")
        row.append(items_summary)
        writer.writerow(row)

    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sales_export.csv"'},
    )


@router.get("/{sale_id}", response_model=SaleResponse)
def get_sale_detail(
    sale_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("sales:read")),
) -> SaleResponse:
    """Return full sale detail with line items and cost snapshot."""
    include_cost = has_permission(tenant.role, "ai:read_finance")
    sale = (
        db.query(Sale)
        .options(joinedload(Sale.items))
        .filter(Sale.id == sale_id, Sale.business_id == tenant.business.id)
        .first()
    )
    if sale is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found")
    return _to_sale_response(sale, include_cost)


@router.post("/", response_model=SaleResponse, status_code=status.HTTP_201_CREATED)
def create_sale(
    payload: SaleCreate,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("sales:create")),
) -> SaleResponse:
    """Create a multi-item POS sale with Decimal totals, invoice number, and idempotency."""
    include_cost = has_permission(tenant.role, "ai:read_finance")
    idem_key = (idempotency_key_header or payload.idempotency_key or "").strip() or None

    if idem_key is not None:
        existing = (
            db.query(Sale)
            .options(joinedload(Sale.items))
            .filter(
                Sale.business_id == tenant.business.id,
                Sale.idempotency_key == idem_key,
            )
            .first()
        )
        if existing is not None:
            return _to_sale_response(existing, include_cost)

    # Combine duplicate product lines in the same cart cleanly
    merged_quantities: dict[int, int] = {}
    for item in payload.items:
        merged_quantities[item.product_id] = merged_quantities.get(item.product_id, 0) + item.quantity

    products = (
        db.query(Product)
        .filter(
            Product.business_id == tenant.business.id,
            Product.id.in_(list(merged_quantities.keys())),
        )
        .all()
    )
    products_by_id = {p.id: p for p in products}

    subtotal = Decimal("0.00")
    total_cost = Decimal("0.00")
    sale_items: list[SaleItem] = []

    for pid, qty in merged_quantities.items():
        product = products_by_id.get(pid)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product #{pid} not found",
            )
        if product.is_archived:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot record a sale for archived product '{product.name}'",
            )

        unit_price = _q2(Decimal(str(product.selling_price)))
        unit_cost = _q2(Decimal(str(product.cost_price)))
        line_total = _q2(unit_price * qty)
        line_cost = _q2(unit_cost * qty)

        subtotal = _q2(subtotal + line_total)
        total_cost = _q2(total_cost + line_cost)

        sale_items.append(
            SaleItem(
                product_id=product.id,
                product_name=product.name,
                sku=product.sku,
                quantity=qty,
                unit_price=unit_price,
                unit_cost=unit_cost,
                line_total=line_total,
                line_cost=line_cost,
            )
        )

    tax_rate = _q2(Decimal(str(tenant.business.tax_rate)))
    tax_amount = _q2(subtotal * tax_rate / Decimal("100"))
    total_amount = _q2(subtotal + tax_amount)

    invoice_number = _allocate_invoice_number(db, tenant.business.id)

    sale = Sale(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        invoice_number=invoice_number,
        idempotency_key=idem_key,
        subtotal_amount=subtotal,
        tax_rate=tax_rate,
        tax_amount=tax_amount,
        total_amount=total_amount,
        total_cost=total_cost,
        payment_method=payload.payment_method.strip(),
        customer_name=payload.customer_name.strip(),
        status="completed",
        items=sale_items,
    )
    db.add(sale)
    db.flush()

    for item in sale.items:
        apply_stock_movement(
            db,
            business_id=tenant.business.id,
            product=products_by_id[item.product_id],
            user_id=tenant.user.id,
            movement_type="sale",
            quantity_delta=-item.quantity,
            reference_type="sale",
            reference_id=sale.id,
            reason=f"Invoice {invoice_number} ({sale.customer_name})",
        )

    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="sale.create",
        entity_type="sale",
        entity_id=sale.id,
        before=None,
        after={"invoice_number": sale.invoice_number, "total_amount": str(sale.total_amount), "status": "completed"},
    )
    db.commit()
    db.refresh(sale)
    invalidate_dashboard_cache(tenant.business.id)
    return _to_sale_response(sale, include_cost)


def _void_sale_record(
    sale: Sale,
    reason: str,
    db: Session,
    tenant: TenantContext,
) -> Sale:
    """Void a completed sale and restore stock atomically in the ledger."""
    if sale.status == "voided":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sale is already voided",
        )

    sale.status = "voided"
    sale.void_reason = reason.strip()
    sale.voided_at = datetime.now(timezone.utc)

    for item in sale.items:
        product = (
            db.query(Product)
            .filter(Product.id == item.product_id, Product.business_id == tenant.business.id)
            .first()
        )
        if product is not None:
            apply_stock_movement(
                db,
                business_id=tenant.business.id,
                product=product,
                user_id=tenant.user.id,
                movement_type="sale_void",
                quantity_delta=item.quantity,
                reference_type="sale",
                reference_id=sale.id,
                reason=f"Voided {sale.invoice_number}: {sale.void_reason}",
            )

    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="sale.void",
        entity_type="sale",
        entity_id=sale.id,
        before={"status": "completed"},
        after={"status": "voided", "void_reason": sale.void_reason},
    )
    db.commit()
    db.refresh(sale)
    invalidate_dashboard_cache(tenant.business.id)
    return sale


@router.post("/{sale_id}/void", response_model=SaleResponse)
def void_sale(
    sale_id: int,
    payload: SaleVoidRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("sales:manage")),
) -> SaleResponse:
    """Void a completed sale with a reason and restore stock atomically."""
    include_cost = has_permission(tenant.role, "ai:read_finance")
    sale = (
        db.query(Sale)
        .options(joinedload(Sale.items))
        .filter(Sale.id == sale_id, Sale.business_id == tenant.business.id)
        .first()
    )
    if sale is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found")

    voided = _void_sale_record(sale, payload.reason, db, tenant)
    return _to_sale_response(voided, include_cost)


@router.delete("/{sale_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_sale(
    sale_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("sales:manage")),
) -> None:
    """Void a sale (preserving invoice audit trail) and restore stock."""
    sale = (
        db.query(Sale)
        .options(joinedload(Sale.items))
        .filter(Sale.id == sale_id, Sale.business_id == tenant.business.id)
        .first()
    )
    if sale is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sale not found")

    _void_sale_record(sale, "Voided via POS", db, tenant)
