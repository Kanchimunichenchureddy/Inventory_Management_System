import csv
import io
import math

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.category import Category
from app.models.inventory import StockLevel
from app.models.product import Product
from app.models.purchase import Purchase
from app.models.sale import SaleItem
from app.routers.audit import record_audit
from app.routers.inventory import apply_stock_movement
from app.schemas.product import (
    ProductCreate,
    ProductImportReport,
    ProductImportRequest,
    ProductImportRowError,
    ProductPageResponse,
    ProductResponse,
    ProductUpdate,
)

router = APIRouter(prefix="/products", tags=["Products"])


def _normalize_barcode(barcode: str | None) -> str | None:
    if barcode is None:
        return None
    cleaned = barcode.strip()
    return cleaned or None


def _ensure_unique_sku_and_barcode(
    db: Session,
    business_id: int,
    sku: str,
    barcode: str | None,
    exclude_product_id: int | None = None,
) -> None:
    sku_query = db.query(Product).filter(
        Product.business_id == business_id,
        Product.sku == sku,
    )
    if exclude_product_id is not None:
        sku_query = sku_query.filter(Product.id != exclude_product_id)
    if sku_query.first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Product with SKU '{sku}' already exists in this store",
        )

    if barcode is not None:
        barcode_query = db.query(Product).filter(
            Product.business_id == business_id,
            Product.barcode == barcode,
        )
        if exclude_product_id is not None:
            barcode_query = barcode_query.filter(Product.id != exclude_product_id)
        if barcode_query.first() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Product with barcode '{barcode}' already exists in this store",
            )


def _resolve_category_name(
    db: Session,
    business_id: int,
    category_id: int | None,
    fallback_name: str,
) -> tuple[int | None, str]:
    if category_id is None:
        return None, fallback_name.strip() or "General"
    cat = (
        db.query(Category)
        .filter(Category.id == category_id, Category.business_id == business_id)
        .first()
    )
    if cat is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category not found in this business",
        )
    return cat.id, cat.name


def create_pending_product_for_purchase(
    db: Session,
    *,
    business_id: int,
    user_id: int,
    name: str,
    sku: str,
    cost_price: float,
    selling_price: float,
    category: str = "General",
    unit: str = "pcs",
    barcode: str | None = None,
    low_stock_threshold: int = 10,
) -> Product:
    """
    Create (or reuse) a pending-receipt Product + StockLevel for a draft Purchase.
    Remains hidden from Products & POS until the Purchase is received.
    """
    clean_name = name.strip()
    clean_sku = sku.strip()
    clean_barcode = _normalize_barcode(barcode)
    if not clean_name or not clean_sku:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Product name and SKU are required",
        )

    existing = (
        db.query(Product)
        .filter(Product.business_id == business_id, Product.sku == clean_sku)
        .first()
    )
    matched_cat = (
        db.query(Category)
        .filter(Category.business_id == business_id, Category.name.ilike(category.strip() or "General"))
        .first()
    )
    resolved_cat_id = matched_cat.id if matched_cat is not None else None
    resolved_cat_name = matched_cat.name if matched_cat is not None else (category.strip() or "General")

    if existing is not None:
        if not existing.is_pending_receipt:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Product with SKU '{clean_sku}' already exists in this store — select it from existing products.",
            )
        existing.name = clean_name
        existing.selling_price = float(selling_price)
        existing.category_id = resolved_cat_id
        existing.category = resolved_cat_name
        existing.unit = unit.strip() or "pcs"
        existing.low_stock_threshold = low_stock_threshold
        if clean_barcode is not None:
            existing.barcode = clean_barcode
        db.flush()
        return existing

    if clean_barcode is not None:
        dup_barcode = (
            db.query(Product)
            .filter(Product.business_id == business_id, Product.barcode == clean_barcode)
            .first()
        )
        if dup_barcode is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Product with barcode '{clean_barcode}' already exists in this store",
            )

    product = Product(
        business_id=business_id,
        user_id=user_id,
        category_id=resolved_cat_id,
        name=clean_name,
        sku=clean_sku,
        barcode=clean_barcode,
        category=resolved_cat_name,
        unit=unit.strip() or "pcs",
        cost_price=float(cost_price),
        selling_price=float(selling_price),
        stock_quantity=0,
        low_stock_threshold=low_stock_threshold,
        is_archived=True,
        is_pending_receipt=True,
    )
    db.add(product)
    db.flush()
    db.add(StockLevel(business_id=business_id, product_id=product.id, quantity_on_hand=0))
    db.flush()
    return product


@router.get("/", response_model=list[ProductResponse])
def list_products(
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:read")),
) -> list[Product]:
    """List grocery products belonging to the active business (active by default)."""
    query = db.query(Product).filter(
        Product.business_id == tenant.business.id,
        Product.is_pending_receipt.is_(False),
    )
    if not include_archived:
        query = query.filter(Product.is_archived.is_(False))
    return query.order_by(Product.id.desc()).all()


@router.get("/catalog", response_model=ProductPageResponse)
def list_product_catalog(
    search: str = Query(default=""),
    category: str = Query(default=""),
    category_id: int | None = Query(default=None),
    include_archived: bool = Query(default=False),
    low_stock_only: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:read")),
) -> ProductPageResponse:
    """Search, filter, and paginate the active business product catalog."""
    query = db.query(Product).filter(
        Product.business_id == tenant.business.id,
        Product.is_pending_receipt.is_(False),
    )

    if not include_archived:
        query = query.filter(Product.is_archived.is_(False))
    if search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Product.name.ilike(pattern),
                Product.sku.ilike(pattern),
                Product.barcode.ilike(pattern),
            )
        )
    if category.strip():
        query = query.filter(Product.category == category.strip())
    if category_id is not None:
        query = query.filter(Product.category_id == category_id)
    if low_stock_only:
        query = query.filter(Product.stock_quantity <= Product.low_stock_threshold)

    total = query.count()
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    items = query.order_by(Product.id.desc()).offset(offset).limit(page_size).all()

    return ProductPageResponse(
        items=[ProductResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post("/", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:write")),
) -> Product:
    """Direct product creation is disabled; products enter via Purchases / Invoice OCR receipt."""
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Direct product creation is disabled. Purchase products from a supplier via Purchase Orders or Invoice OCR and receive them to add to your catalog.",
    )


@router.post("/import", response_model=ProductImportReport)
def import_products_csv(
    payload: ProductImportRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:write")),
) -> ProductImportReport:
    """Direct bulk product CSV creation is disabled; products enter via Purchases / Invoice OCR."""
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Direct bulk product import is disabled. Upload supplier invoices in Invoice OCR or create Purchase Orders and receive them to add products.",
    )


@router.put("/{product_id}", response_model=ProductResponse)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:write")),
) -> Product:
    """Update product fields; any direct stock_quantity change writes a ledger adjustment."""
    product = (
        db.query(Product)
        .filter(
            Product.id == product_id,
            Product.business_id == tenant.business.id,
            Product.is_pending_receipt.is_(False),
        )
        .first()
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    update_data = payload.model_dump(exclude_unset=True)
    new_sku = update_data.get("sku", product.sku).strip()
    new_barcode = (
        _normalize_barcode(update_data["barcode"])
        if "barcode" in update_data
        else product.barcode
    )
    _ensure_unique_sku_and_barcode(
        db, tenant.business.id, new_sku, new_barcode, exclude_product_id=product.id
    )

    if "category_id" in update_data:
        cat_id, cat_name = _resolve_category_name(
            db,
            tenant.business.id,
            update_data["category_id"],
            update_data.get("category") or product.category,
        )
        product.category_id = cat_id
        product.category = cat_name
        update_data.pop("category_id", None)
        update_data.pop("category", None)

    requested_stock = update_data.pop("stock_quantity", None)

    for field, value in update_data.items():
        if field == "barcode":
            product.barcode = new_barcode
        elif isinstance(value, str):
            setattr(product, field, value.strip())
        else:
            setattr(product, field, value)

    if requested_stock is not None and requested_stock != product.stock_quantity:
        delta = requested_stock - product.stock_quantity
        apply_stock_movement(
            db,
            business_id=tenant.business.id,
            product=product,
            user_id=tenant.user.id,
            movement_type="adjustment",
            quantity_delta=delta,
            reference_type="product",
            reference_id=product.id,
            reason="Product edit stock adjustment",
        )

    db.commit()
    db.refresh(product)
    return product


@router.post("/{product_id}/archive", response_model=ProductResponse)
def archive_product(
    product_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:write")),
) -> Product:
    """Archive a product so it stays out of active sales while keeping sale history."""
    product = (
        db.query(Product)
        .filter(
            Product.id == product_id,
            Product.business_id == tenant.business.id,
            Product.is_pending_receipt.is_(False),
        )
        .first()
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    product.is_archived = True
    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="product.archive",
        entity_type="product",
        entity_id=product.id,
        before={"is_archived": False},
        after={"is_archived": True},
    )
    db.commit()
    db.refresh(product)
    return product


@router.post("/{product_id}/restore", response_model=ProductResponse)
def restore_product(
    product_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:write")),
) -> Product:
    """Restore an archived product back into the active catalog."""
    product = (
        db.query(Product)
        .filter(
            Product.id == product_id,
            Product.business_id == tenant.business.id,
            Product.is_pending_receipt.is_(False),
        )
        .first()
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    product.is_archived = False
    db.commit()
    db.refresh(product)
    return product


@router.delete("/{product_id}")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:write")),
) -> dict[str, str | bool]:
    """Delete an unused product permanently, or archive it if sales/purchase history exists."""
    product = (
        db.query(Product)
        .filter(
            Product.id == product_id,
            Product.business_id == tenant.business.id,
            Product.is_pending_receipt.is_(False),
        )
        .first()
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    has_sales = db.query(SaleItem.id).filter(SaleItem.product_id == product.id).first() is not None
    has_purchases = db.query(Purchase.id).filter(Purchase.product_id == product.id).first() is not None

    if has_sales or has_purchases:
        orig_sku = product.sku
        suffix = f"__del_{product.id}"
        freed_sku = f"{orig_sku[: 64 - len(suffix)]}{suffix}"
        product.is_archived = True
        product.sku = freed_sku
        product.barcode = None
        record_audit(
            db,
            business_id=tenant.business.id,
            user=tenant.user,
            action="product.archive",
            entity_type="product",
            entity_id=product.id,
            before={"is_archived": False, "sku": orig_sku},
            after={"is_archived": True, "sku": freed_sku},
        )
        db.commit()
        return {
            "deleted": False,
            "archived": True,
            "message": f"'{product.name}' has sales/purchase history, so it was archived and SKU '{orig_sku}' was freed for reuse.",
        }

    name = product.name
    sku = product.sku
    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="product.delete",
        entity_type="product",
        entity_id=product.id,
        before={"name": name, "sku": sku},
        after=None,
    )
    db.delete(product)
    db.commit()
    return {
        "deleted": True,
        "archived": False,
        "message": f"'{name}' was permanently deleted.",
    }
