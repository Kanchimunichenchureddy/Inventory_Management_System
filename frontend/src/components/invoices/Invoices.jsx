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
            product_id: item.product_id ? String(item.product_id) : "",
          }))
        : products.length > 0
          ? [
              {
                product_id: String(products[0].id),
                raw_name: "Manual Entry",
                quantity: 1,
                unit_cost: products[0].cost_price,
                confidence: 0.5,
                low_confidence: true,
              },
            ]
          : []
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
    if (reviewItems.some((item) => !item.product_id)) {
      setError("Select a product for every line item before confirming.");
      return;
    }
    setError("");
    setNotice("");
    try {
      const confirmed = await confirmInvoiceDraft(selected.id, {
        supplier_id: reviewSupplierId ? Number(reviewSupplierId) : null,
        supplier_name: reviewSupplierName,
        is_paid: false,
        items: reviewItems.map((item) => ({
          product_id: Number(item.product_id),
          raw_name: item.raw_name || "",
          quantity: Number(item.quantity),
          unit_cost: Number(item.unit_cost),
        })),
      });
      setSelected(confirmed);
      setNotice(
        `Confirmed! Created draft Purchase Order(s): #${confirmed.confirmed_purchase_ids.join(", #")}`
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
          No invoices uploaded yet. Upload a `.txt`/`.json` invoice or click &quot;Test Sample Invoice&quot;.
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
              <input
                type="text"
                placeholder="Supplier name"
                value={reviewSupplierName}
                onChange={(e) => setReviewSupplierName(e.target.value)}
                disabled={selected.status === "confirmed"}
              />
            </div>

            <div className="review-items">
              {reviewItems.map((item, idx) => (
                <div
                  key={idx}
                  className={`review-item-row ${item.low_confidence ? "low-conf" : ""}`}
                >
                  <div className="item-conf-row">
                    <span>Raw: {item.raw_name}</span>
                    <span className={`badge ${item.low_confidence ? "warning" : "success"}`}>
                      {Math.round(item.confidence * 100)}% conf
                    </span>
                  </div>
                  <div className="review-item-inputs">
                    <select
                      value={item.product_id}
                      disabled={selected.status === "confirmed"}
                      onChange={(e) => {
                        const next = [...reviewItems];
                        next[idx] = { ...next[idx], product_id: e.target.value };
                        setReviewItems(next);
                      }}
                    >
                      <option value="" disabled>
                        Select product...
                      </option>
                      {products.map((p) => (
                        <option key={p.id} value={String(p.id)}>
                          {p.name} ({p.sku})
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      min="1"
                      value={item.quantity}
                      disabled={selected.status === "confirmed"}
                      onChange={(e) => {
                        const next = [...reviewItems];
                        next[idx] = { ...next[idx], quantity: e.target.value };
                        setReviewItems(next);
                      }}
                    />
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      value={item.unit_cost}
                      disabled={selected.status === "confirmed"}
                      onChange={(e) => {
                        const next = [...reviewItems];
                        next[idx] = { ...next[idx], unit_cost: e.target.value };
                        setReviewItems(next);
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>

            {selected.status !== "confirmed" && products.length > 0 && (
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
