import { useEffect, useState } from "react";
import {
  confirmInvoiceDraft,
  fetchInvoiceDetail,
  fetchInvoices,
  retryInvoiceOcr,
  uploadInvoiceFile,
} from "../../api/invoices";
import { fetchProducts } from "../../api/products";
import { fetchSuppliers } from "../../api/suppliers";
import "./Invoices.css";

export default function Invoices({ refreshKey, onDataChanged }) {
  const [invoices, setInvoices] = useState([]);
  const [products, setProducts] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [selected, setSelected] = useState(null);
  const [reviewSupplierId, setReviewSupplierId] = useState("");
  const [reviewSupplierName, setReviewSupplierName] = useState("");
  const [reviewItems, setReviewItems] = useState([]);
  const [fallbackText, setFallbackText] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [invData, prodData, supData] = await Promise.all([
          fetchInvoices(),
          fetchProducts(),
          fetchSuppliers(),
        ]);
        if (active) {
          setInvoices(invData);
          setProducts(prodData);
          setSuppliers(supData);
        }
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [refreshKey]);

  function populateReview(detail) {
    setSelected(detail);
    setReviewSupplierId(detail.matched_supplier_id ? String(detail.matched_supplier_id) : "");
    setReviewSupplierName(detail.supplier_name || "");
    setReviewItems(
      detail.items.length > 0
        ? detail.items.map((item) => ({
            ...item,
            product_id: item.product_id ? String(item.product_id) : "__new__",
            sku: item.sku || "",
            selling_price:
              item.selling_price !== null && item.selling_price !== undefined
                ? String(item.selling_price)
                : "",
            category: item.category || "General",
            unit: item.unit || "pcs",
          }))
        : [
            {
              product_id: products.length > 0 ? String(products[0].id) : "__new__",
              raw_name: "",
              sku: "",
              selling_price: "",
              category: "General",
              unit: "pcs",
              quantity: 1,
              unit_cost: products.length > 0 ? products[0].cost_price : 0,
              confidence: 0.5,
              low_confidence: true,
            },
          ]
    );
  }

  async function handleFileUpload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setError("");
    setNotice("");
    try {
      const detail = await uploadInvoiceFile(file, file.name);
      populateReview(detail);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      event.target.value = "";
    }
  }

  async function handleUploadSample() {
    setError("");
    setNotice("");
    const firstProd = products[0];
    const sampleName = firstProd ? firstProd.name : "Organic Apples";
    const sampleSku = firstProd ? firstProd.sku : "APL-001";
    const sampleCost = firstProd ? firstProd.cost_price.toFixed(2) : "2.00";
    const sampleText = [
      `Supplier: ${suppliers[0]?.name || "Valley Farms"}`,
      `Invoice: INV-OCR-${Date.now().toString().slice(-4)}`,
      `Date: ${new Date().toISOString().slice(0, 10)}`,
      `Item: ${sampleName} | SKU: ${sampleSku} | Qty: 10 | UnitCost: ${sampleCost} | Total: ${(10 * Number(sampleCost)).toFixed(2)}`,
      `Subtotal: ${(10 * Number(sampleCost)).toFixed(2)}`,
      `Tax: 0.00`,
      `Total: ${(10 * Number(sampleCost)).toFixed(2)}`,
    ].join("\n");
    try {
      const blob = new Blob([sampleText], { type: "text/plain" });
      const detail = await uploadInvoiceFile(blob, "sample_invoice.txt");
      populateReview(detail);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleSelectInvoice(invoiceId) {
    setError("");
    setNotice("");
    try {
      const detail = await fetchInvoiceDetail(invoiceId);
      populateReview(detail);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRetry() {
    if (!selected) return;
    setError("");
    try {
      const updated = await retryInvoiceOcr(selected.id, fallbackText || null);
      populateReview(updated);
      setFallbackText("");
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleConfirm(event) {
    event.preventDefault();
    if (!selected || reviewItems.length === 0) return;
    for (const item of reviewItems) {
      if (!item.product_id) {
        setError("Select an existing product or '+ Create New Product' for every line item.");
        return;
      }
      if (item.product_id === "__new__") {
        if (!String(item.raw_name || "").trim() || !String(item.sku || "").trim()) {
          setError("Product Name and SKU are required for every new product line.");
          return;
        }
        if (item.selling_price === "" || Number(item.selling_price) < 0 || Number.isNaN(Number(item.selling_price))) {
          setError(`Enter a valid Selling Price for new SKU '${item.sku}'.`);
          return;
        }
      }
    }
    setError("");
    setNotice("");
    try {
      const confirmed = await confirmInvoiceDraft(selected.id, {
        supplier_id: reviewSupplierId ? Number(reviewSupplierId) : null,
        supplier_name: reviewSupplierName,
        is_paid: false,
        items: reviewItems.map((item) =>
          item.product_id === "__new__"
            ? {
                product_id: null,
                raw_name: String(item.raw_name).trim(),
                sku: String(item.sku).trim(),
                selling_price: Number(item.selling_price),
                category: String(item.category || "General").trim() || "General",
                unit: String(item.unit || "pcs").trim() || "pcs",
                quantity: Number(item.quantity),
                unit_cost: Number(item.unit_cost),
              }
            : {
                product_id: Number(item.product_id),
                raw_name: item.raw_name || "",
                quantity: Number(item.quantity),
                unit_cost: Number(item.unit_cost),
              }
        ),
      });
      setSelected(confirmed);
      setNotice(
        `Confirmed! Created draft Purchase Order(s): #${confirmed.confirmed_purchase_ids.join(", #")}. Go to Purchase Orders and click Receive to add them to Products & Inventory.`
      );
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <section className="module-card invoices-module">
      <div className="module-header">
        <div>
          <h3>Invoice OCR &amp; Draft Purchase Review</h3>
          <p className="module-subtitle">
            Upload invoices, verify low-confidence fields side-by-side &amp; confirm into draft POs
          </p>
        </div>
        <div className="invoice-upload-actions">
          <button type="button" className="mini-btn" onClick={handleUploadSample}>
            Test Sample Invoice
          </button>
          <label className="primary-btn upload-btn">
            Upload Invoice
            <input
              type="file"
              accept=".txt,.json,.csv,.png,.jpg,.jpeg,.pdf"
              hidden
              onChange={handleFileUpload}
            />
          </label>
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}
      {notice && <div className="module-notice">{notice}</div>}

      {loading ? (
        <p className="empty-text">Loading invoices...</p>
      ) : invoices.length === 0 ? (
        <p className="empty-text">
          No invoices uploaded yet. Upload a `.txt`/`.json`/`.csv` or image/PDF invoice, or click &quot;Test Sample Invoice&quot;.
        </p>
      ) : (
        <ul className="invoice-list">
          {invoices.map((inv) => (
            <li key={inv.id} className="invoice-row">
              <div>
                <strong>{inv.filename}</strong>{" "}
                <span
                  className={`badge ${
                    inv.status === "confirmed"
                      ? "success"
                      : inv.status === "failed"
                        ? "danger"
                        : "info"
                  }`}
                >
                  {inv.status}
                </span>
                <div className="sku-meta">
                  {inv.supplier_name || "Unparsed"} ·{" "}
                  {inv.total_amount !== null ? `$${inv.total_amount.toFixed(2)}` : "No total"} ·{" "}
                  {inv.overall_confidence !== null
                    ? `Conf: ${Math.round(inv.overall_confidence * 100)}%`
                    : "Manual fallback needed"}
                </div>
              </div>
              <button
                type="button"
                className="mini-btn"
                onClick={() => handleSelectInvoice(inv.id)}
              >
                Review
              </button>
            </li>
          ))}
        </ul>
      )}

      {selected && (
        <div className="review-grid">
          <div className="review-pane">
            <h4>Source Document ({selected.filename})</h4>
            <pre className="raw-preview">
              {selected.raw_preview || "No text preview available."}
            </pre>
            {selected.status !== "confirmed" && (
              <div className="retry-box">
                <textarea
                  rows={3}
                  placeholder="Optional: paste corrected OCR text and click Retry OCR..."
                  value={fallbackText}
                  onChange={(e) => setFallbackText(e.target.value)}
                />
                <button type="button" className="mini-btn" onClick={handleRetry}>
                  Retry OCR
                </button>
              </div>
            )}
          </div>

          <form className="review-pane" onSubmit={handleConfirm}>
            <div className="detail-top">
              <h4>Extracted Draft Review</h4>
              <span className={`badge ${selected.reconciliation_ok ? "success" : "warning"}`}>
                {selected.reconciliation_ok ? "Totals Reconciled" : "Mismatch Warning"}
              </span>
            </div>

            {selected.error_message && (
              <div className="module-error">{selected.error_message}</div>
            )}
            {selected.reconciliation_note && (
              <div className="sku-meta">{selected.reconciliation_note}</div>
            )}

            <div className="review-header-fields">
              <label className="review-field">
                <span>Matched Supplier</span>
                <select
                  value={reviewSupplierId}
                  onChange={(e) => setReviewSupplierId(e.target.value)}
                  disabled={selected.status === "confirmed"}
                >
                  <option value="">Use text supplier name...</option>
                  {suppliers.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="review-field">
                <span>Supplier Name</span>
                <input
                  type="text"
                  placeholder="Supplier name"
                  value={reviewSupplierName}
                  onChange={(e) => setReviewSupplierName(e.target.value)}
                  disabled={selected.status === "confirmed"}
                />
              </label>
            </div>

            <div className="review-items">
              {reviewItems.map((item, idx) => {
                const linePreview = (
                  (Number(item.quantity) || 0) * (Number(item.unit_cost) || 0)
                ).toFixed(2);
                return (
                  <div
                    key={idx}
                    className={`review-item-row ${item.low_confidence ? "low-conf" : ""}`}
                  >
                    <div className="item-conf-row">
                      <span>
                        <strong>Item #{idx + 1}:</strong> {item.raw_name || "New Line Item"}
                      </span>
                      <div className="item-conf-meta">
                        <span className="line-total-pill">Line Total: ${linePreview}</span>
                        <span className={`badge ${item.low_confidence ? "warning" : "success"}`}>
                          {Math.round(item.confidence * 100)}% conf
                        </span>
                      </div>
                    </div>

                    <div className="review-item-inputs primary-line-inputs">
                      <label className="review-field field-wide">
                        <span>Action / Catalog Product</span>
                        <select
                          value={item.product_id}
                          disabled={selected.status === "confirmed"}
                          onChange={(e) => {
                            const next = [...reviewItems];
                            next[idx] = { ...next[idx], product_id: e.target.value };
                            setReviewItems(next);
                          }}
                        >
                          <option value="__new__">+ Create New Product (on Receive)</option>
                          {products.map((p) => (
                            <option key={p.id} value={String(p.id)}>
                              {p.name} ({p.sku})
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="review-field">
                        <span>Quantity *</span>
                        <input
                          type="number"
                          min="1"
                          placeholder="Qty"
                          value={item.quantity}
                          disabled={selected.status === "confirmed"}
                          onChange={(e) => {
                            const next = [...reviewItems];
                            next[idx] = { ...next[idx], quantity: e.target.value };
                            setReviewItems(next);
                          }}
                        />
                      </label>
                      <label className="review-field">
                        <span>Unit Cost ($) *</span>
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          placeholder="0.00"
                          value={item.unit_cost}
                          disabled={selected.status === "confirmed"}
                          onChange={(e) => {
                            const next = [...reviewItems];
                            next[idx] = { ...next[idx], unit_cost: e.target.value };
                            setReviewItems(next);
                          }}
                        />
                      </label>
                    </div>

                    {item.product_id === "__new__" && (
                      <div className="review-item-inputs new-product-inputs">
                        <label className="review-field field-wide">
                          <span>Product Name *</span>
                          <input
                            type="text"
                            placeholder="e.g. Organic Apples"
                            value={item.raw_name}
                            disabled={selected.status === "confirmed"}
                            onChange={(e) => {
                              const next = [...reviewItems];
                              next[idx] = { ...next[idx], raw_name: e.target.value };
                              setReviewItems(next);
                            }}
                            required
                          />
                        </label>
                        <label className="review-field">
                          <span>SKU *</span>
                          <input
                            type="text"
                            placeholder="e.g. APL-001"
                            value={item.sku}
                            disabled={selected.status === "confirmed"}
                            onChange={(e) => {
                              const next = [...reviewItems];
                              next[idx] = { ...next[idx], sku: e.target.value };
                              setReviewItems(next);
                            }}
                            required
                          />
                        </label>
                        <label className="review-field">
                          <span>Selling Price ($) *</span>
                          <input
                            type="number"
                            step="0.01"
                            min="0"
                            placeholder="0.00"
                            value={item.selling_price}
                            disabled={selected.status === "confirmed"}
                            onChange={(e) => {
                              const next = [...reviewItems];
                              next[idx] = { ...next[idx], selling_price: e.target.value };
                              setReviewItems(next);
                            }}
                            required
                          />
                        </label>
                        <label className="review-field">
                          <span>Category</span>
                          <input
                            type="text"
                            placeholder="General"
                            value={item.category}
                            disabled={selected.status === "confirmed"}
                            onChange={(e) => {
                              const next = [...reviewItems];
                              next[idx] = { ...next[idx], category: e.target.value };
                              setReviewItems(next);
                            }}
                          />
                        </label>
                        <label className="review-field">
                          <span>Unit</span>
                          <input
                            type="text"
                            placeholder="pcs, kg, L"
                            value={item.unit}
                            disabled={selected.status === "confirmed"}
                            onChange={(e) => {
                              const next = [...reviewItems];
                              next[idx] = { ...next[idx], unit: e.target.value };
                              setReviewItems(next);
                            }}
                          />
                        </label>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {selected.status !== "confirmed" && reviewItems.length > 0 && (
              <button type="submit" className="primary-btn">
                Confirm -&gt; Create Draft Purchase(s)
              </button>
            )}
          </form>
        </div>
      )}
    </section>
  );
}
