import csv
import io
import json
import re
import uuid
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.gemini import extract_invoice_with_gemini
from app.database import get_db
from app.dependencies.auth import TenantContext, require_permission
from app.models.invoice import InvoiceUpload, SupplierAliasMemory
from app.models.product import Product
from app.models.purchase import Purchase
from app.models.supplier import Supplier
from app.routers.audit import record_audit
from app.routers.products import create_pending_product_for_purchase
from app.schemas.invoice import (
    ExtractedInvoiceItem,
    InvoiceConfirmRequest,
    InvoiceRetryRequest,
    InvoiceUploadResponse,
)

router = APIRouter(prefix="/invoices", tags=["Invoices"])

ALLOWED_INVOICE_EXTS = {".txt", ".json", ".csv", ".png", ".jpg", ".jpeg", ".pdf"}
MAX_INVOICE_BYTES = 5 * 1024 * 1024
UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "uploads" / "invoices"
CENT = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(CENT, rounding=ROUND_HALF_UP)


def _match_supplier(db: Session, business_id: int, raw_name: str | None) -> tuple[int | None, float]:
    if not raw_name:
        return None, 0.35
    norm = raw_name.strip().lower()
    alias = (
        db.query(SupplierAliasMemory)
        .filter(
            SupplierAliasMemory.business_id == business_id,
            SupplierAliasMemory.alias_type == "supplier",
            SupplierAliasMemory.raw_key == norm,
        )
        .first()
    )
    # Direct name matching takes precedence over learned alias memory so a
    # poisoned/wrong alias cannot override an obvious catalog match.
    suppliers = db.query(Supplier).filter(Supplier.business_id == business_id).all()
    for sup in suppliers:
        if sup.name.strip().lower() == norm:
            return sup.id, 0.96
    for sup in suppliers:
        if norm in sup.name.strip().lower() or sup.name.strip().lower() in norm:
            return sup.id, 0.80
    if alias is not None:
        return alias.target_id, 0.98
    return None, 0.60


def _match_product(
    db: Session,
    business_id: int,
    raw_name: str,
    sku: str | None,
) -> tuple[int | None, float]:
    norm = raw_name.strip().lower()
    products = (
        db.query(Product)
        .filter(
            Product.business_id == business_id,
            Product.is_archived.is_(False),
            Product.is_pending_receipt.is_(False),
        )
        .all()
    )
    # Direct SKU / name matching takes precedence over learned alias memory so
    # a stale or poisoned alias cannot override an obvious catalog match.
    if sku:
        for p in products:
            if p.sku.strip().lower() == sku.strip().lower():
                return p.id, 0.97
    for p in products:
        if p.name.strip().lower() == norm:
            return p.id, 0.94
    for p in products:
        if norm in p.name.strip().lower() or p.name.strip().lower() in norm:
            return p.id, 0.78

    alias = (
        db.query(SupplierAliasMemory)
        .filter(
            SupplierAliasMemory.business_id == business_id,
            SupplierAliasMemory.alias_type == "product",
            SupplierAliasMemory.raw_key == norm,
        )
        .first()
    )
    if alias is not None:
        # Only trust the alias if its target is an active product in this business.
        target = next((p for p in products if p.id == alias.target_id), None)
        if target is not None:
            return alias.target_id, 0.96
    return None, 0.45


def _parse_csv_invoice(raw_text: str) -> dict:
    """Parse a CSV invoice containing line items and optional supplier/invoice columns."""
    reader = csv.DictReader(io.StringIO(raw_text.lstrip("\ufeff").strip()))
    if not reader.fieldnames:
        raise ValueError("CSV invoice missing header row")

    normalized_headers = {(h or "").strip().lower() for h in reader.fieldnames}
    item_keys = {"item", "raw_name", "name", "product", "product_name", "description"}
    qty_keys = {"quantity", "qty", "units"}
    cost_keys = {"unit_cost", "cost_price", "cost", "price", "unit_price"}
    if not (normalized_headers & item_keys) or not (normalized_headers & (qty_keys | cost_keys)):
        raise ValueError("CSV header does not match invoice line-item columns")

    supplier_name = ""
    invoice_number = ""
    invoice_date: str | None = None
    tax_amount = 0.0
    items: list[dict] = []

    for raw_row in reader:
        if None in raw_row:
            continue
        row = {
            (k or "").strip().lower(): (v or "").strip()
            for k, v in raw_row.items()
            if k is not None and isinstance(v, (str, type(None)))
        }
        if not any(row.values()):
            continue

        if not supplier_name:
            supplier_name = (
                row.get("supplier_name") or row.get("supplier") or row.get("vendor") or ""
            )
        if not invoice_number:
            invoice_number = (
                row.get("invoice_number") or row.get("invoice_no") or row.get("invoice") or ""
            )
        if invoice_date is None:
            invoice_date = row.get("invoice_date") or row.get("date") or None
        if tax_amount == 0.0 and (row.get("tax_amount") or row.get("tax")):
            try:
                tax_amount = float((row.get("tax_amount") or row.get("tax") or "0").lstrip("$"))
            except ValueError:
                pass

        raw_name = (
            row.get("raw_name")
            or row.get("item")
            or row.get("product_name")
            or row.get("product")
            or row.get("name")
            or row.get("description")
            or ""
        )
        if not raw_name:
            continue

        sku = (row.get("sku") or row.get("item_code") or row.get("code") or "").strip() or None
        qty_raw = row.get("quantity") or row.get("qty") or row.get("units") or "1"
        cost_raw = (
            row.get("unit_cost")
            or row.get("cost_price")
            or row.get("cost")
            or row.get("unit_price")
            or row.get("price")
            or "0"
        )
        total_raw = row.get("line_total") or row.get("total") or row.get("amount") or ""
        sell_raw = row.get("selling_price") or row.get("retail_price") or ""
        cat_raw = row.get("category") or ""
        unit_raw = row.get("unit") or ""

        try:
            qty = max(1, int(float(qty_raw)))
            uc = float(cost_raw.lstrip("$"))
            lt = float(total_raw.lstrip("$")) if total_raw else round(qty * uc, 2)
            sp = float(sell_raw.lstrip("$")) if sell_raw else None
        except ValueError as exc:
            raise ValueError(f"Invalid numeric values in CSV invoice row for '{raw_name}'") from exc

        items.append({
            "raw_name": raw_name,
            "sku": sku,
            "selling_price": sp,
            "category": cat_raw or None,
            "unit": unit_raw or None,
            "quantity": qty,
            "unit_cost": uc,
            "line_total": lt,
        })

    if not items:
        raise ValueError("CSV invoice contains no extractable line items")

    subtotal = round(sum(i["line_total"] for i in items), 2)
    return {
        "supplier_name": supplier_name,
        "invoice_number": invoice_number,
        "invoice_date": invoice_date,
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "total_amount": round(subtotal + tax_amount, 2),
        "items": items,
    }


def _parse_invoice_text(raw_text: str, filename: str = "") -> dict:
    """
    Deterministic OCR extraction engine supporting JSON, CSV, and structured text invoices.
    Raises ValueError if content is unparseable.
    """
    stripped = raw_text.lstrip("\ufeff").strip()
    if not stripped:
        raise ValueError("Empty invoice content")

    # 1. JSON invoice fixture
    if stripped.startswith("{"):
        data = json.loads(stripped)
        items = data.get("items") or []
        if not items:
            raise ValueError("JSON invoice contains no line items")
        return {
            "supplier_name": str(data.get("supplier_name") or data.get("supplier") or "").strip(),
            "invoice_number": str(data.get("invoice_number") or "").strip(),
            "invoice_date": str(data.get("invoice_date") or "").strip() or None,
            "subtotal": data.get("subtotal"),
            "tax_amount": float(data.get("tax_amount") or 0.0),
            "total_amount": data.get("total_amount"),
            "items": items,
        }

    # 2. CSV invoice file or comma-delimited line-item table
    if filename.lower().endswith(".csv"):
        return _parse_csv_invoice(stripped)

    # 2. Structured text invoice
    supplier_match = re.search(r"(?im)^(?:supplier|vendor|from)\s*:\s*(.+)$", stripped)
    inv_match = re.search(r"(?im)^(?:invoice(?:\s*#|\s*no\.?|\s*number)?)\s*:\s*(.+)$", stripped)
    date_match = re.search(r"(?im)^(?:date|invoice\s*date)\s*:\s*(.+)$", stripped)
    sub_match = re.search(r"(?im)^subtotal\s*:\s*\$?\s*([0-9]+(?:\.[0-9]+)?)", stripped)
    tax_match = re.search(r"(?im)^tax\s*:\s*\$?\s*([0-9]+(?:\.[0-9]+)?)", stripped)
    tot_match = re.search(r"(?im)^total\s*:\s*\$?\s*([0-9]+(?:\.[0-9]+)?)", stripped)

    items: list[dict] = []
    # Pattern A: Item: Apples | SKU: APL-1 | Qty: 10 | UnitCost: 2.00 | Total: 20.00
    for line in stripped.splitlines():
        if "|" in line and re.search(r"(?i)qty", line):
            name_m = re.search(r"(?i)(?:item|product|name)\s*:\s*([^|]+)", line)
            sku_m = re.search(r"(?i)sku\s*:\s*([^|]+)", line)
            qty_m = re.search(r"(?i)qty\s*:\s*([0-9]+)", line)
            cost_m = re.search(r"(?i)(?:unit\s*cost|unit_cost|cost|price)\s*:\s*\$?\s*([0-9]+(?:\.[0-9]+)?)", line)
            tot_m = re.search(r"(?i)total\s*:\s*\$?\s*([0-9]+(?:\.[0-9]+)?)", line)
            if name_m and qty_m and cost_m:
                qty = int(qty_m.group(1))
                uc = float(cost_m.group(1))
                lt = float(tot_m.group(1)) if tot_m else round(qty * uc, 2)
                items.append({
                    "raw_name": name_m.group(1).strip(),
                    "sku": sku_m.group(1).strip() if sku_m else None,
                    "quantity": qty,
                    "unit_cost": uc,
                    "line_total": lt,
                })
                continue

        # Pattern B: Organic Apples x 10 @ 2.00 = 20.00
        compact = re.match(
            r"^\s*(.+?)\s+[xX×]\s*([0-9]+)\s*@\s*\$?\s*([0-9]+(?:\.[0-9]+)?)(?:\s*=\s*\$?\s*([0-9]+(?:\.[0-9]+)?))?\s*$",
            line,
        )
        if compact:
            qty = int(compact.group(2))
            uc = float(compact.group(3))
            lt = float(compact.group(4)) if compact.group(4) else round(qty * uc, 2)
            items.append({
                "raw_name": compact.group(1).strip(),
                "sku": None,
                "quantity": qty,
                "unit_cost": uc,
                "line_total": lt,
            })

    if not items:
        first_line = stripped.splitlines()[0]
        if "," in first_line:
            return _parse_csv_invoice(stripped)
        raise ValueError("No structured invoice line items could be extracted")

    return {
        "supplier_name": supplier_match.group(1).strip() if supplier_match else "",
        "invoice_number": inv_match.group(1).strip() if inv_match else "",
        "invoice_date": date_match.group(1).strip() if date_match else None,
        "subtotal": float(sub_match.group(1)) if sub_match else None,
        "tax_amount": float(tax_match.group(1)) if tax_match else 0.0,
        "total_amount": float(tot_match.group(1)) if tot_match else None,
        "items": items,
    }


def _run_extraction(
    db: Session,
    invoice: InvoiceUpload,
    raw_bytes: bytes,
) -> None:
    """Run deterministic parser first for structured text/JSON, falling back to Gemini OCR for images/PDFs/freeform."""
    parsed: dict | None = None
    parse_err: Exception | None = None
    try:
        raw_text = raw_bytes.decode("utf-8")
        parsed = _parse_invoice_text(raw_text, filename=invoice.filename)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        parse_err = exc

    if parsed is None:
        parsed = extract_invoice_with_gemini(raw_bytes, invoice.filename)

    if parsed is None:
        invoice.status = "failed"
        invoice.error_message = f"OCR extraction failed ({parse_err or 'unparseable content'}). Use manual fallback or retry."
        invoice.reconciliation_ok = False
        invoice.reconciliation_note = "Unparseable file"
        return

    sup_name = parsed["supplier_name"] or "Unknown Supplier"
    sup_id, sup_conf = _match_supplier(db, invoice.business_id, sup_name)

    extracted_items: list[ExtractedInvoiceItem] = []
    line_sum = 0.0
    conf_scores = [sup_conf]

    for raw_item in parsed["items"]:
        raw_name = str(raw_item.get("raw_name") or raw_item.get("name") or "Unknown Item").strip()
        sku = raw_item.get("sku")
        qty = max(1, int(raw_item.get("quantity", 1)))
        uc = round(float(raw_item.get("unit_cost", 0.0)), 2)
        lt = round(float(raw_item.get("line_total", qty * uc)), 2)
        line_sum += lt

        prod_id, prod_conf = _match_product(db, invoice.business_id, raw_name, sku)
        if abs(qty * uc - lt) > 0.02:
            prod_conf = min(prod_conf, 0.55)
        conf_scores.append(prod_conf)

        extracted_items.append(
            ExtractedInvoiceItem(
                product_id=prod_id,
                raw_name=raw_name,
                sku=sku,
                selling_price=(
                    round(float(raw_item["selling_price"]), 2)
                    if raw_item.get("selling_price") is not None
                    else None
                ),
                category=raw_item.get("category"),
                unit=raw_item.get("unit"),
                quantity=qty,
                unit_cost=uc,
                line_total=lt,
                confidence=round(prod_conf, 2),
                low_confidence=prod_conf < 0.75,
            )
        )

    line_sum = round(line_sum, 2)
    tax = round(float(parsed.get("tax_amount") or 0.0), 2)
    subtotal = round(float(parsed["subtotal"]), 2) if parsed.get("subtotal") is not None else line_sum
    total = (
        round(float(parsed["total_amount"]), 2)
        if parsed.get("total_amount") is not None
        else round(subtotal + tax, 2)
    )

    expected_total = round(line_sum + tax, 2)
    reconciliation_ok = abs(expected_total - total) <= 0.02
    reconciliation_note = (
        "Line totals + tax match invoice total."
        if reconciliation_ok
        else f"Total mismatch: lines ({line_sum:.2f}) + tax ({tax:.2f}) = {expected_total:.2f}, invoice states {total:.2f}"
    )

    invoice.status = "extracted"
    invoice.error_message = None
    invoice.supplier_name = sup_name
    invoice.matched_supplier_id = sup_id
    invoice.invoice_number = parsed.get("invoice_number") or f"OCR-{invoice.id}"
    invoice.invoice_date = parsed.get("invoice_date")
    invoice.subtotal = subtotal
    invoice.tax_amount = tax
    invoice.total_amount = total
    invoice.overall_confidence = round(sum(conf_scores) / len(conf_scores), 2)
    invoice.reconciliation_ok = reconciliation_ok
    invoice.reconciliation_note = reconciliation_note
    invoice.extracted_json = json.dumps([item.model_dump() for item in extracted_items])


def _to_invoice_response(invoice: InvoiceUpload, include_preview: bool = False) -> InvoiceUploadResponse:
    items = [ExtractedInvoiceItem(**x) for x in json.loads(invoice.extracted_json or "[]")]
    confirmed_ids = json.loads(invoice.confirmed_purchase_ids_json or "[]")
    preview: str | None = None
    if include_preview:
        path = UPLOAD_ROOT / str(invoice.business_id) / Path(invoice.stored_filename).name
        if path.exists():
            try:
                preview = path.read_text(encoding="utf-8")[:4000]
            except UnicodeDecodeError:
                preview = f"[Binary file: {invoice.filename} ({invoice.file_size_bytes} bytes)]"

    return InvoiceUploadResponse(
        id=invoice.id,
        business_id=invoice.business_id,
        user_id=invoice.user_id,
        filename=invoice.filename,
        content_type=invoice.content_type,
        file_size_bytes=invoice.file_size_bytes,
        status=invoice.status,
        error_message=invoice.error_message,
        supplier_name=invoice.supplier_name,
        matched_supplier_id=invoice.matched_supplier_id,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        subtotal=invoice.subtotal,
        tax_amount=invoice.tax_amount,
        total_amount=invoice.total_amount,
        overall_confidence=invoice.overall_confidence,
        reconciliation_ok=invoice.reconciliation_ok,
        reconciliation_note=invoice.reconciliation_note,
        items=items,
        confirmed_purchase_ids=confirmed_ids,
        raw_preview=preview,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
    )


@router.get("/", response_model=list[InvoiceUploadResponse])
def list_invoices(
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("invoices:read")),
) -> list[InvoiceUploadResponse]:
    """List uploaded invoices for the active business."""
    rows = (
        db.query(InvoiceUpload)
        .filter(InvoiceUpload.business_id == tenant.business.id)
        .order_by(InvoiceUpload.id.desc())
        .all()
    )
    return [_to_invoice_response(row) for row in rows]


@router.post("/upload", response_model=InvoiceUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_invoice(
    request: Request,
    x_filename: str = Header(default="invoice.txt", alias="X-Filename"),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("invoices:write")),
) -> InvoiceUploadResponse:
    """Upload a supplier invoice file and run OCR extraction into a draft review."""
    ext = Path(x_filename).suffix.lower()
    if ext not in ALLOWED_INVOICE_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported invoice file type",
        )

    content = await request.body()
    if len(content) == 0 or len(content) > MAX_INVOICE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invoice file must be non-empty and under 5 MB",
        )

    business_dir = UPLOAD_ROOT / str(tenant.business.id)
    business_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"inv_{uuid.uuid4().hex[:12]}{ext}"
    (business_dir / stored_name).write_bytes(content)

    invoice = InvoiceUpload(
        business_id=tenant.business.id,
        user_id=tenant.user.id,
        filename=Path(x_filename).name,
        stored_filename=stored_name,
        content_type=request.headers.get("content-type", "text/plain"),
        file_size_bytes=len(content),
        status="pending",
    )
    db.add(invoice)
    db.flush()

    _run_extraction(db, invoice, content)
    db.commit()
    db.refresh(invoice)
    return _to_invoice_response(invoice, include_preview=True)


@router.get("/{invoice_id}", response_model=InvoiceUploadResponse)
def get_invoice_detail(
    invoice_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("invoices:read")),
) -> InvoiceUploadResponse:
    """Return full extracted fields, confidence, and raw preview for side-by-side review."""
    invoice = (
        db.query(InvoiceUpload)
        .filter(InvoiceUpload.id == invoice_id, InvoiceUpload.business_id == tenant.business.id)
        .first()
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return _to_invoice_response(invoice, include_preview=True)


@router.get("/{invoice_id}/file")
def download_invoice_file(
    invoice_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("invoices:read")),
) -> FileResponse:
    """Download the raw uploaded invoice file (tenant-isolated)."""
    invoice = (
        db.query(InvoiceUpload)
        .filter(InvoiceUpload.id == invoice_id, InvoiceUpload.business_id == tenant.business.id)
        .first()
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    path = UPLOAD_ROOT / str(tenant.business.id) / Path(invoice.stored_filename).name
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice file missing")
    return FileResponse(path, filename=invoice.filename)


@router.post("/{invoice_id}/retry", response_model=InvoiceUploadResponse)
def retry_invoice_ocr(
    invoice_id: int,
    payload: InvoiceRetryRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("invoices:write")),
) -> InvoiceUploadResponse:
    """Retry OCR extraction on an invoice (optionally using pasted fallback text)."""
    invoice = (
        db.query(InvoiceUpload)
        .filter(InvoiceUpload.id == invoice_id, InvoiceUpload.business_id == tenant.business.id)
        .first()
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    if payload and payload.override_text:
        content = payload.override_text.encode("utf-8")
        path = UPLOAD_ROOT / str(tenant.business.id) / Path(invoice.stored_filename).name
        path.write_bytes(content)
    else:
        path = UPLOAD_ROOT / str(tenant.business.id) / Path(invoice.stored_filename).name
        content = path.read_bytes() if path.exists() else b""

    _run_extraction(db, invoice, content)
    db.commit()
    db.refresh(invoice)
    return _to_invoice_response(invoice, include_preview=True)


@router.post("/{invoice_id}/confirm", response_model=InvoiceUploadResponse)
def confirm_invoice_to_draft_purchases(
    invoice_id: int,
    payload: InvoiceConfirmRequest,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(require_permission("invoices:write")),
) -> InvoiceUploadResponse:
    """
    Human-in-the-loop confirmation: creates DRAFT Purchase orders (never posts stock directly)
    and stores supplier & product alias memory for future OCR runs.
    """
    invoice = (
        db.query(InvoiceUpload)
        .filter(InvoiceUpload.id == invoice_id, InvoiceUpload.business_id == tenant.business.id)
        .first()
    )
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if invoice.status == "confirmed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invoice has already been confirmed into draft purchases",
        )

    supplier_id = payload.supplier_id
    supplier_name = payload.supplier_name.strip()
    if supplier_id is not None:
        sup = (
            db.query(Supplier)
            .filter(Supplier.id == supplier_id, Supplier.business_id == tenant.business.id)
            .first()
        )
        if sup is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")
        supplier_name = sup.name

        # Learn supplier alias memory if extracted supplier_name differs
        if invoice.supplier_name:
            raw_sup_key = invoice.supplier_name.strip().lower()
            existing_alias = (
                db.query(SupplierAliasMemory)
                .filter(
                    SupplierAliasMemory.business_id == tenant.business.id,
                    SupplierAliasMemory.alias_type == "supplier",
                    SupplierAliasMemory.raw_key == raw_sup_key,
                )
                .first()
            )
            if existing_alias is None:
                db.add(
                    SupplierAliasMemory(
                        business_id=tenant.business.id,
                        alias_type="supplier",
                        raw_key=raw_sup_key,
                        target_id=sup.id,
                    )
                )
            else:
                existing_alias.target_id = sup.id
    elif not supplier_name:
        supplier_name = invoice.supplier_name or "Unknown Supplier"

    created_po_ids: list[int] = []
    for item in payload.items:
        if item.product_id is not None:
            prod = (
                db.query(Product)
                .filter(Product.id == item.product_id, Product.business_id == tenant.business.id)
                .first()
            )
            if prod is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Product #{item.product_id} not found",
                )
        else:
            assert item.sku is not None and item.selling_price is not None
            prod = create_pending_product_for_purchase(
                db,
                business_id=tenant.business.id,
                user_id=tenant.user.id,
                name=item.raw_name,
                sku=item.sku,
                cost_price=float(item.unit_cost),
                selling_price=float(item.selling_price),
                category=item.category,
                unit=item.unit,
                barcode=item.barcode,
                low_stock_threshold=item.low_stock_threshold,
            )

        unit_cost = _q2(item.unit_cost)
        total_cost = _q2(unit_cost * item.quantity)
        po = Purchase(
            business_id=tenant.business.id,
            user_id=tenant.user.id,
            product_id=prod.id,
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            quantity=item.quantity,
            unit_cost=unit_cost,
            total_cost=total_cost,
            status="draft",
            is_paid=payload.is_paid,
        )
        db.add(po)
        db.flush()
        created_po_ids.append(po.id)

        if item.product_id is not None and item.raw_name.strip():
            raw_prod_key = item.raw_name.strip().lower()
            # Only remember the mapping when it is a genuine override (the raw
            # name does not already match the selected product by name/SKU), so
            # confirming an auto-matched item does not create redundant aliases.
            if raw_prod_key != prod.name.strip().lower() and raw_prod_key != prod.sku.strip().lower():
                existing_prod_alias = (
                    db.query(SupplierAliasMemory)
                    .filter(
                        SupplierAliasMemory.business_id == tenant.business.id,
                        SupplierAliasMemory.alias_type == "product",
                        SupplierAliasMemory.raw_key == raw_prod_key,
                    )
                    .first()
                )
                if existing_prod_alias is None:
                    db.add(
                        SupplierAliasMemory(
                            business_id=tenant.business.id,
                            alias_type="product",
                            raw_key=raw_prod_key,
                            target_id=prod.id,
                        )
                    )
                else:
                    existing_prod_alias.target_id = prod.id

    invoice.status = "confirmed"
    invoice.matched_supplier_id = supplier_id
    invoice.supplier_name = supplier_name
    invoice.confirmed_purchase_ids_json = json.dumps(created_po_ids)

    record_audit(
        db,
        business_id=tenant.business.id,
        user=tenant.user,
        action="invoice.confirm_draft_po",
        entity_type="invoice_upload",
        entity_id=invoice.id,
        before={"status": "extracted"},
        after={"status": "confirmed", "draft_purchase_ids": created_po_ids},
    )
    db.commit()
    db.refresh(invoice)
    return _to_invoice_response(invoice, include_preview=True)
