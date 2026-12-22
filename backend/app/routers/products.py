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


@router.get("/", response_model=list[ProductResponse])
def list_products(
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:read")),
) -> list[Product]:
    """List grocery products belonging to the active business (active by default)."""
    query = db.query(Product).filter(Product.business_id == tenant.business.id)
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
    query = db.query(Product).filter(Product.business_id == tenant.business.id)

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
    """Create a grocery product and record opening_stock in the inventory ledger."""
    sku = payload.sku.strip()
    barcode = _normalize_barcode(payload.barcode)
    _ensure_unique_sku_and_barcode(db, tenant.business.id, sku, barcode)
    cat_id, cat_name = _resolve_category_name(
        db, tenant.business.id, payload.category_id, payload.category
    )

    opening_qty = payload.stock_quantity
    product = Product(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        category_id=cat_id,
        name=payload.name.strip(),
        sku=sku,
        barcode=barcode,
        category=cat_name,
        unit=payload.unit.strip(),
        cost_price=payload.cost_price,
        selling_price=payload.selling_price,
        stock_quantity=0,
        low_stock_threshold=payload.low_stock_threshold,
        expiry_date=payload.expiry_date,
    )
    db.add(product)
    db.flush()

    db.add(StockLevel(business_id=tenant.business.id, product_id=product.id, quantity_on_hand=0))
    db.flush()

    if opening_qty > 0:
        apply_stock_movement(
            db,
            business_id=tenant.business.id,
            product=product,
            user_id=tenant.user.id,
            movement_type="opening_stock",
            quantity_delta=opening_qty,
            reference_type="product",
            reference_id=product.id,
            reason="Initial opening stock",
        )

    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="product.create",
        entity_type="product",
        entity_id=product.id,
        before=None,
        after={"name": product.name, "sku": product.sku, "selling_price": product.selling_price, "stock_quantity": product.stock_quantity},
    )
    db.commit()
    db.refresh(product)
    return product


@router.post("/import", response_model=ProductImportReport)
def import_products_csv(
    payload: ProductImportRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("products:write")),
) -> ProductImportReport:
    """Validate and optionally import products from CSV with opening stock ledger rows."""
    reader = csv.DictReader(io.StringIO(payload.csv_content.strip()))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV header row is required (name,sku,category,unit,cost_price,selling_price,stock_quantity)",
        )

    existing_categories = {
        cat.name.strip().lower(): cat
        for cat in db.query(Category)
        .filter(Category.business_id == tenant.business.id)
        .all()
    }
    existing_skus = {
        row[0]
        for row in db.query(Product.sku)
        .filter(Product.business_id == tenant.business.id)
        .all()
    }
    existing_barcodes = {
        row[0]
        for row in db.query(Product.barcode)
        .filter(Product.business_id == tenant.business.id, Product.barcode.is_not(None))
        .all()
    }
    seen_skus: set[str] = set()
    seen_barcodes: set[str] = set()

    errors: list[ProductImportRowError] = []
    valid_entries: list[tuple[Product, int]] = []
    total_rows = 0

    for row_num, raw_row in enumerate(reader, start=2):
        total_rows += 1
        if None in raw_row:
            raw_sku = str(raw_row.get("sku") or "").strip()
            errors.append(
                ProductImportRowError(
                    row=row_num,
                    sku=raw_sku or "-",
                    error="Malformed CSV row: extra comma found (wrap values containing commas in double quotes)",
                )
            )
            continue

        row = {
            (k or "").strip().lower(): (v or "").strip()
            for k, v in raw_row.items()
            if k is not None and isinstance(v, (str, type(None)))
        }
        name = row.get("name", "")
        sku = row.get("sku", "")
        barcode = _normalize_barcode(row.get("barcode"))
        category_name = row.get("category") or "General"
        unit = row.get("unit") or "pcs"

        if not name or not sku:
            errors.append(
                ProductImportRowError(row=row_num, sku=sku or "-", error="Missing required name or sku")
            )
            continue

        if sku in existing_skus or sku in seen_skus:
            errors.append(
                ProductImportRowError(row=row_num, sku=sku, error=f"Duplicate SKU '{sku}'")
            )
            continue

        if barcode is not None and (barcode in existing_barcodes or barcode in seen_barcodes):
            errors.append(
                ProductImportRowError(
                    row=row_num, sku=sku, error=f"Duplicate barcode '{barcode}'"
                )
            )
            continue

        try:
            cost_price = float(row.get("cost_price", "0") or 0)
            selling_price = float(row.get("selling_price", "0") or 0)
            stock_quantity = int(row.get("stock_quantity", "0") or 0)
            low_stock_threshold = int(row.get("low_stock_threshold", "10") or 10)
        except ValueError:
            errors.append(
                ProductImportRowError(row=row_num, sku=sku, error="Invalid numeric price or stock")
            )
            continue

        if cost_price < 0 or selling_price < 0 or stock_quantity < 0 or low_stock_threshold < 0:
            errors.append(
                ProductImportRowError(
                    row=row_num, sku=sku, error="Prices and stock quantities must be non-negative"
                )
            )
            continue

        seen_skus.add(sku)
        if barcode is not None:
            seen_barcodes.add(barcode)

        matched_cat = existing_categories.get(category_name.strip().lower())
        resolved_cat_id = matched_cat.id if matched_cat is not None else None
        resolved_cat_name = matched_cat.name if matched_cat is not None else category_name

        valid_entries.append(
            (
                Product(
                    business_id=tenant.business.id,
                    user_id=tenant.user.id,
                    category_id=resolved_cat_id,
                    name=name,
                    sku=sku,
                    barcode=barcode,
                    category=resolved_cat_name,
                    unit=unit,
                    cost_price=cost_price,
                    selling_price=selling_price,
                    stock_quantity=0,
                    low_stock_threshold=low_stock_threshold,
                ),
                stock_quantity,
            )
        )

    created_count = 0
    if not payload.dry_run and valid_entries:
        for product, opening_qty in valid_entries:
            db.add(product)
            db.flush()
            db.add(
                StockLevel(
                    business_id=tenant.business.id,
                    product_id=product.id,
                    quantity_on_hand=0,
                )
            )
            db.flush()
            if opening_qty > 0:
                apply_stock_movement(
                    db,
                    business_id=tenant.business.id,
                    product=product,
                    user_id=tenant.user.id,
                    movement_type="opening_stock",
                    quantity_delta=opening_qty,
                    reference_type="product",
                    reference_id=product.id,
                    reason="CSV import opening stock",
                )
        created_count = len(valid_entries)
        record_audit(
            db,
            business_id=tenant.business.id,
            user=tenant.user,
            action="product.csv_import",
            entity_type="product",
            entity_id=None,
            before=None,
            after={
                "created_count": created_count,
                "skipped_count": len(errors),
                "skus": [p.sku for p, _ in valid_entries],
            },
        )
        db.commit()

    return ProductImportReport(
        dry_run=payload.dry_run,
        total_rows=total_rows,
        valid_rows=len(valid_entries),
        created_count=created_count,
        skipped_count=len(errors),
        errors=errors,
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
        )
        .first()
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    has_sales = db.query(SaleItem.id).filter(SaleItem.product_id == product.id).first() is not None
    has_purchases = db.query(Purchase.id).filter(Purchase.product_id == product.id).first() is not None

    if has_sales or has_purchases:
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
        return {
            "deleted": False,
            "archived": True,
            "message": f"'{product.name}' has sales/purchase history, so it was archived to preserve records.",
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
