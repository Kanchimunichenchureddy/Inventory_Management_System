from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.inventory import StockMovement
from app.models.product import Product
from app.models.purchase import Purchase
from app.models.sale import Sale
from app.models.supplier import Supplier
from app.routers.audit import record_audit
from app.routers.dashboard import invalidate_dashboard_cache
from app.routers.inventory import apply_stock_movement, ensure_stock_level
from app.routers.products import create_pending_product_for_purchase
from app.schemas.purchase import PurchaseCreate, PurchaseResponse, PurchaseUpdate

router = APIRouter(prefix="/purchases", tags=["Purchases"])
CENT = Decimal("0.01")


def _q2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _to_purchase_response(purchase: Purchase) -> PurchaseResponse:
    """Map a Purchase ORM object to PurchaseResponse including cost-change flag."""
    prev_cost = (
        _q2(Decimal(str(purchase.previous_avg_cost)))
        if purchase.previous_avg_cost is not None
        else None
    )
    new_cost = (
        _q2(Decimal(str(purchase.new_avg_cost)))
        if purchase.new_avg_cost is not None
        else None
    )
    costs_changed = prev_cost is not None and new_cost is not None and prev_cost != new_cost
    return PurchaseResponse(
        id=purchase.id,
        business_id=purchase.business_id,
        user_id=purchase.user_id,
        product_id=purchase.product_id,
        product_name=purchase.product.name if purchase.product else None,
        product_sku=purchase.product.sku if purchase.product else None,
        product_is_pending=bool(purchase.product.is_pending_receipt) if purchase.product else False,
        supplier_id=purchase.supplier_id,
        supplier_name=purchase.supplier_name,
        quantity=purchase.quantity,
        unit_cost=_q2(Decimal(str(purchase.unit_cost))),
        total_cost=_q2(Decimal(str(purchase.total_cost))),
        previous_avg_cost=prev_cost,
        new_avg_cost=new_cost,
        costs_changed=costs_changed,
        status=purchase.status,
        is_paid=purchase.is_paid,
        received_at=purchase.received_at,
        cancelled_at=purchase.cancelled_at,
        purchased_at=purchase.purchased_at,
    )


def _receive_purchase_record(
    purchase: Purchase,
    db: Session,
    tenant: TenantContext,
) -> Purchase:
    """Receive a draft purchase: compute moving-average cost, add stock, update supplier balance."""
    if purchase.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only draft purchases can be received (current status: {purchase.status})",
        )

    product = (
        db.query(Product)
        .filter(Product.id == purchase.product_id, Product.business_id == tenant.business.id)
        .first()
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    level = ensure_stock_level(db, tenant.business.id, product)
    current_qty = level.quantity_on_hand
    current_cost = _q2(Decimal(str(product.cost_price)))
    incoming_cost = _q2(Decimal(str(purchase.unit_cost)))

    if product.is_pending_receipt:
        product.is_pending_receipt = False
        product.is_archived = False

    if current_qty <= 0:
        new_avg = incoming_cost
    else:
        total_value = (Decimal(current_qty) * current_cost) + (
            Decimal(purchase.quantity) * incoming_cost
        )
        new_avg = _q2(total_value / Decimal(current_qty + purchase.quantity))

    purchase.previous_avg_cost = current_cost
    purchase.new_avg_cost = new_avg
    purchase.status = "received"
    purchase.received_at = datetime.now(timezone.utc)

    product.cost_price = float(new_avg)

    apply_stock_movement(
        db,
        business_id=tenant.business.id,
        product=product,
        user_id=tenant.user.id,
        movement_type="purchase",
        quantity_delta=purchase.quantity,
        reference_type="purchase",
        reference_id=purchase.id,
        reason=f"Received PO #{purchase.id} from {purchase.supplier_name}",
    )

    if not purchase.is_paid and purchase.supplier_id is not None:
        supplier = (
            db.query(Supplier)
            .filter(
                Supplier.id == purchase.supplier_id,
                Supplier.business_id == tenant.business.id,
            )
            .first()
        )
        if supplier is not None:
            current_bal = _q2(Decimal(str(supplier.outstanding_balance)))
            supplier.outstanding_balance = _q2(
                current_bal + _q2(Decimal(str(purchase.total_cost)))
            )

    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="purchase.receive",
        entity_type="purchase",
        entity_id=purchase.id,
        before={"status": "draft", "avg_cost": str(purchase.previous_avg_cost)},
        after={"status": "received", "avg_cost": str(purchase.new_avg_cost), "quantity": purchase.quantity},
    )
    db.commit()
    db.refresh(purchase)
    invalidate_dashboard_cache(tenant.business.id)
    return purchase


def _cancel_purchase_record(
    purchase: Purchase,
    db: Session,
    tenant: TenantContext,
) -> PurchaseResponse:
    """Cancel a draft or reversible received purchase; refuse if goods were sold."""
    if purchase.status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Purchase is already cancelled",
        )

    if purchase.status == "draft":
        purchase.status = "cancelled"
        purchase.cancelled_at = datetime.now(timezone.utc)
        response_snapshot = _to_purchase_response(purchase)

        pending_prod = (
            db.query(Product)
            .filter(
                Product.id == purchase.product_id,
                Product.business_id == tenant.business.id,
                Product.is_pending_receipt.is_(True),
            )
            .first()
        )
        if pending_prod is not None:
            other_po_exists = (
                db.query(Purchase.id)
                .filter(
                    Purchase.business_id == tenant.business.id,
                    Purchase.product_id == pending_prod.id,
                    Purchase.id != purchase.id,
                )
                .first()
                is not None
            )
            if not other_po_exists:
                db.delete(pending_prod)
        db.commit()
        return response_snapshot

    product = (
        db.query(Product)
        .filter(Product.id == purchase.product_id, Product.business_id == tenant.business.id)
        .first()
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    level = ensure_stock_level(db, tenant.business.id, product)
    if level.quantity_on_hand < purchase.quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot cancel purchase: stocked goods have already been sold",
        )

    receive_mv = (
        db.query(StockMovement)
        .filter(
            StockMovement.business_id == tenant.business.id,
            StockMovement.product_id == purchase.product_id,
            StockMovement.reference_type == "purchase",
            StockMovement.reference_id == purchase.id,
            StockMovement.movement_type == "purchase",
        )
        .order_by(StockMovement.id.desc())
        .first()
    )
    if receive_mv is not None:
        sold_after = (
            db.query(StockMovement)
            .join(Sale, Sale.id == StockMovement.reference_id)
            .filter(
                StockMovement.business_id == tenant.business.id,
                StockMovement.product_id == purchase.product_id,
                StockMovement.movement_type == "sale",
                StockMovement.id > receive_mv.id,
                Sale.status == "completed",
            )
            .first()
        )
        if sold_after is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot cancel purchase: goods were sold after receipt",
            )

    apply_stock_movement(
        db,
        business_id=tenant.business.id,
        product=product,
        user_id=tenant.user.id,
        movement_type="purchase_reversal",
        quantity_delta=-purchase.quantity,
        reference_type="purchase",
        reference_id=purchase.id,
        reason=f"Cancelled PO #{purchase.id}",
    )

    if purchase.previous_avg_cost is not None:
        product.cost_price = float(_q2(Decimal(str(purchase.previous_avg_cost))))

    if not purchase.is_paid and purchase.supplier_id is not None:
        supplier = (
            db.query(Supplier)
            .filter(
                Supplier.id == purchase.supplier_id,
                Supplier.business_id == tenant.business.id,
            )
            .first()
        )
        if supplier is not None:
            current_bal = _q2(Decimal(str(supplier.outstanding_balance)))
            supplier.outstanding_balance = max(
                Decimal("0.00"),
                _q2(current_bal - _q2(Decimal(str(purchase.total_cost)))),
            )

    purchase.status = "cancelled"
    purchase.cancelled_at = datetime.now(timezone.utc)
    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="purchase.cancel",
        entity_type="purchase",
        entity_id=purchase.id,
        before={"status": "received"},
        after={"status": "cancelled"},
    )
    db.commit()
    db.refresh(purchase)
    invalidate_dashboard_cache(tenant.business.id)
    return _to_purchase_response(purchase)


@router.get("/", response_model=list[PurchaseResponse])
def list_purchases(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("purchases:read")),
) -> list[PurchaseResponse]:
    """List all supplier restock purchases belonging to the active business."""
    purchases = (
        db.query(Purchase)
        .options(joinedload(Purchase.product))
        .filter(Purchase.business_id == tenant.business.id)
        .order_by(Purchase.id.desc())
        .all()
    )
    return [_to_purchase_response(purchase) for purchase in purchases]


@router.post("/", response_model=PurchaseResponse, status_code=status.HTTP_201_CREATED)
def create_purchase(
    payload: PurchaseCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("purchases:write")),
) -> PurchaseResponse:
    """Create a draft purchase order (existing product or inline new product) and optionally receive it."""
    if payload.product_id is not None:
        product = (
            db.query(Product)
            .filter(
                Product.id == payload.product_id,
                Product.business_id == tenant.business.id,
            )
            .first()
        )
        if product is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    else:
        assert payload.new_product is not None
        np = payload.new_product
        product = create_pending_product_for_purchase(
            db,
            business_id=tenant.business.id,
            user_id=tenant.user.id,
            name=np.name,
            sku=np.sku,
            cost_price=float(payload.unit_cost),
            selling_price=float(np.selling_price),
            category=np.category,
            unit=np.unit,
            barcode=np.barcode,
            low_stock_threshold=np.low_stock_threshold,
        )

    supplier_id = payload.supplier_id
    supplier_name = payload.supplier_name.strip()

    if supplier_id is not None:
        supplier = (
            db.query(Supplier)
            .filter(Supplier.id == supplier_id, Supplier.business_id == tenant.business.id)
            .first()
        )
        if supplier is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")
        supplier_name = supplier.name
    elif not supplier_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Either supplier_id or supplier_name is required",
        )

    unit_cost = _q2(payload.unit_cost)
    total_cost = _q2(unit_cost * payload.quantity)

    purchase = Purchase(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        product_id=product.id,
        supplier_id=supplier_id,
        supplier_name=supplier_name,
        quantity=payload.quantity,
        unit_cost=unit_cost,
        total_cost=total_cost,
        status="draft",
        is_paid=payload.is_paid,
    )
    db.add(purchase)
    db.commit()
    db.refresh(purchase)

    if payload.receive_immediately:
        purchase = _receive_purchase_record(purchase, db, tenant)

    return _to_purchase_response(purchase)


@router.post("/{purchase_id}/receive", response_model=PurchaseResponse)
def receive_purchase(
    purchase_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("purchases:write")),
) -> PurchaseResponse:
    """Receive a draft purchase, update stock & moving-average cost."""
    purchase = (
        db.query(Purchase)
        .options(joinedload(Purchase.product))
        .filter(Purchase.id == purchase_id, Purchase.business_id == tenant.business.id)
        .first()
    )
    if purchase is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")

    received = _receive_purchase_record(purchase, db, tenant)
    return _to_purchase_response(received)


@router.post("/{purchase_id}/cancel", response_model=PurchaseResponse)
def cancel_purchase(
    purchase_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("purchases:write")),
) -> PurchaseResponse:
    """Cancel a purchase (refuses if received goods were already sold)."""
    purchase = (
        db.query(Purchase)
        .options(joinedload(Purchase.product))
        .filter(Purchase.id == purchase_id, Purchase.business_id == tenant.business.id)
        .first()
    )
    if purchase is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")

    cancelled = _cancel_purchase_record(purchase, db, tenant)
    return cancelled


@router.put("/{purchase_id}", response_model=PurchaseResponse)
def update_purchase(
    purchase_id: int,
    payload: PurchaseUpdate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("purchases:write")),
) -> PurchaseResponse:
    """Update metadata on a draft purchase."""
    purchase = (
        db.query(Purchase)
        .options(joinedload(Purchase.product))
        .filter(Purchase.id == purchase_id, Purchase.business_id == tenant.business.id)
        .first()
    )
    if purchase is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")
    if purchase.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only draft purchases can be edited",
        )

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(purchase, field, value.strip() if isinstance(value, str) else value)

    purchase.unit_cost = _q2(Decimal(str(purchase.unit_cost)))
    purchase.total_cost = _q2(purchase.unit_cost * purchase.quantity)
    db.commit()
    db.refresh(purchase)
    return _to_purchase_response(purchase)


@router.delete("/{purchase_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_purchase(
    purchase_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("purchases:write")),
) -> None:
    """Cancel a purchase (refusing if goods were already sold)."""
    purchase = (
        db.query(Purchase)
        .filter(Purchase.id == purchase_id, Purchase.business_id == tenant.business.id)
        .first()
    )
    if purchase is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")

    _cancel_purchase_record(purchase, db, tenant)
