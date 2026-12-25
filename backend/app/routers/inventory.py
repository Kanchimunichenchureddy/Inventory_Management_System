from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.inventory import StockLevel, StockMovement
from app.models.product import Product
from app.routers.audit import record_audit
from app.schemas.inventory import (
    ReconciliationItem,
    ReconciliationReport,
    StockAdjustmentCreate,
    StockLevelResponse,
    StockMovementResponse,
)

router = APIRouter(prefix="/inventory", tags=["Inventory"])


def ensure_stock_level(db: Session, business_id: int, product: Product) -> StockLevel:
    """Return or initialize the derived StockLevel row for a product."""
    level = (
        db.query(StockLevel)
        .filter(
            StockLevel.business_id == business_id,
            StockLevel.product_id == product.id,
        )
        .first()
    )
    if level is None:
        level = StockLevel(
            business_id=business_id,
            product_id=product.id,
            quantity_on_hand=product.stock_quantity,
        )
        db.add(level)
        db.flush()
    return level


def apply_stock_movement(
    db: Session,
    *,
    business_id: int,
    product: Product,
    user_id: int,
    movement_type: str,
    quantity_delta: int,
    reference_type: str,
    reference_id: int | None = None,
    reason: str = "",
) -> StockMovement:
    """
    Atomically update StockLevel + Product.stock_quantity and append a StockMovement.
    Uses a conditional SQL UPDATE for negative deltas so concurrent double-sales cannot oversell.
    Caller owns db.commit().
    """
    level = ensure_stock_level(db, business_id, product)

    if quantity_delta < 0:
        needed = abs(quantity_delta)
        updated_rows = (
            db.query(StockLevel)
            .filter(
                StockLevel.id == level.id,
                StockLevel.quantity_on_hand >= needed,
            )
            .update(
                {StockLevel.quantity_on_hand: StockLevel.quantity_on_hand - needed},
                synchronize_session=False,
            )
        )
        if updated_rows == 0:
            db.refresh(level)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient stock for '{product.name}' (available: {level.quantity_on_hand})",
            )
        db.expire(level)
        db.refresh(level)
        new_balance = level.quantity_on_hand
    else:
        db.query(StockLevel).filter(StockLevel.id == level.id).update(
            {StockLevel.quantity_on_hand: StockLevel.quantity_on_hand + quantity_delta},
            synchronize_session=False,
        )
        db.expire(level)
        db.refresh(level)
        new_balance = level.quantity_on_hand

    product.stock_quantity = new_balance

    movement = StockMovement(
        business_id=business_id,
        product_id=product.id,
        user_id=user_id,
        movement_type=movement_type,
        quantity_delta=quantity_delta,
        balance_after=new_balance,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=reason.strip(),
    )
    db.add(movement)
    return movement


def _to_level_response(level: StockLevel, product: Product) -> StockLevelResponse:
    return StockLevelResponse(
        id=level.id,
        business_id=level.business_id,
        product_id=product.id,
        product_name=product.name,
        sku=product.sku,
        unit=product.unit,
        low_stock_threshold=product.low_stock_threshold,
        quantity_on_hand=level.quantity_on_hand,
        is_low_stock=level.quantity_on_hand <= product.low_stock_threshold,
        updated_at=level.updated_at,
    )


def _to_movement_response(movement: StockMovement) -> StockMovementResponse:
    return StockMovementResponse(
        id=movement.id,
        business_id=movement.business_id,
        product_id=movement.product_id,
        product_name=movement.product.name if movement.product else None,
        user_id=movement.user_id,
        movement_type=movement.movement_type,
        quantity_delta=movement.quantity_delta,
        balance_after=movement.balance_after,
        reference_type=movement.reference_type,
        reference_id=movement.reference_id,
        reason=movement.reason,
        created_at=movement.created_at,
    )


@router.get("/levels", response_model=list[StockLevelResponse])
def list_stock_levels(
    low_stock_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("inventory:read")),
) -> list[StockLevelResponse]:
    """List current stock levels for all active products in the business."""
    products = (
        db.query(Product)
        .filter(
            Product.business_id == tenant.business.id,
            Product.is_archived.is_(False),
            Product.is_pending_receipt.is_(False),
        )
        .order_by(Product.name.asc())
        .all()
    )
    results: list[StockLevelResponse] = []
    dirty = False
    for product in products:
        level = (
            db.query(StockLevel)
            .filter(
                StockLevel.business_id == tenant.business.id,
                StockLevel.product_id == product.id,
            )
            .first()
        )
        if level is None:
            level = StockLevel(
                business_id=tenant.business.id,
                product_id=product.id,
                quantity_on_hand=product.stock_quantity,
            )
            db.add(level)
            dirty = True
        if low_stock_only and level.quantity_on_hand > product.low_stock_threshold:
            continue
        results.append(_to_level_response(level, product))

    if dirty:
        db.commit()
    return results


@router.get("/low-stock", response_model=list[StockLevelResponse])
def list_low_stock(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("inventory:read")),
) -> list[StockLevelResponse]:
    """Return active products whose stock level is at or below their threshold."""
    return list_stock_levels(low_stock_only=True, db=db, tenant=tenant)


@router.get("/ledger", response_model=list[StockMovementResponse])
def list_stock_ledger(
    product_id: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("inventory:read")),
) -> list[StockMovementResponse]:
    """View the append-only stock movement ledger with running balances."""
    query = (
        db.query(StockMovement)
        .options(joinedload(StockMovement.product))
        .filter(StockMovement.business_id == tenant.business.id)
    )
    if product_id is not None:
        query = query.filter(StockMovement.product_id == product_id)

    movements = query.order_by(StockMovement.id.desc()).limit(limit).all()
    return [_to_movement_response(m) for m in movements]


@router.post(
    "/adjustments",
    response_model=StockMovementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_stock_adjustment(
    payload: StockAdjustmentCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("inventory:write")),
) -> StockMovementResponse:
    """Record a manual inventory adjustment (audit-trailed in stock_movements)."""
    if payload.quantity_delta == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Adjustment quantity_delta must be non-zero",
        )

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

    movement = apply_stock_movement(
        db,
        business_id=tenant.business.id,
        product=product,
        user_id=tenant.user.id,
        movement_type="adjustment",
        quantity_delta=payload.quantity_delta,
        reference_type="adjustment",
        reason=payload.reason,
    )
    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="inventory.adjustment",
        entity_type="product",
        entity_id=product.id,
        before={"stock_quantity": movement.balance_after - payload.quantity_delta},
        after={"stock_quantity": movement.balance_after, "reason": payload.reason},
    )
    db.commit()
    db.refresh(movement)
    return _to_movement_response(movement)


@router.post("/reconcile", response_model=ReconciliationReport)
def reconcile_inventory(
    fix: bool = Query(default=False),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("inventory:reconcile")),
) -> ReconciliationReport:
    """Verify SUM(stock_movements) equals stock_levels & products.stock_quantity."""
    products = (
        db.query(Product)
        .filter(
            Product.business_id == tenant.business.id,
            Product.is_pending_receipt.is_(False),
        )
        .order_by(Product.id.asc())
        .all()
    )

    sums = dict(
        db.query(
            StockMovement.product_id,
            func.coalesce(func.sum(StockMovement.quantity_delta), 0),
        )
        .filter(StockMovement.business_id == tenant.business.id)
        .group_by(StockMovement.product_id)
        .all()
    )

    items: list[ReconciliationItem] = []
    drifts_found = 0

    for product in products:
        level = ensure_stock_level(db, tenant.business.id, product)
        ledger_sum = int(sums.get(product.id, 0))
        drift = level.quantity_on_hand - ledger_sum
        if drift != 0 or product.stock_quantity != ledger_sum:
            drifts_found += 1
            if fix:
                level.quantity_on_hand = ledger_sum
                product.stock_quantity = ledger_sum
                drift = 0

        items.append(
            ReconciliationItem(
                product_id=product.id,
                name=product.name,
                sku=product.sku,
                cached_balance=level.quantity_on_hand,
                ledger_sum=ledger_sum,
                product_stock=product.stock_quantity,
                drift=drift,
            )
        )

    if fix and drifts_found > 0:
        db.commit()

    return ReconciliationReport(
        checked_products=len(products),
        drifts_found=drifts_found,
        items=items,
    )
