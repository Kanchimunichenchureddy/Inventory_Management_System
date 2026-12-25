import { useEffect, useState } from "react";
import { fetchProducts } from "../../api/products";
import {
  createSale,
  exportSalesCsv,
  fetchSaleDetail,
  fetchSales,
  voidSale,
} from "../../api/sales";
import "./Sales.css";

function makeKey() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `idem-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export default function Sales({ refreshKey, activeRole, taxRate = 0, onDataChanged }) {
  const [sales, setSales] = useState([]);
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [scanQuery, setScanQuery] = useState("");
  const [cart, setCart] = useState([]);
  const [undoStack, setUndoStack] = useState([]);
  const [paymentMethod, setPaymentMethod] = useState("Cash");
  const [customerName, setCustomerName] = useState("Walk-in");
  const [idempotencyKey, setIdempotencyKey] = useState(makeKey);
  const [submitting, setSubmitting] = useState(false);

  const [historyFilter, setHistoryFilter] = useState({ status: "", search: "" });
  const [selectedSale, setSelectedSale] = useState(null);
  const [voidTarget, setVoidTarget] = useState(null);
  const [voidReason, setVoidReason] = useState("");

  const canManage = activeRole === "owner" || activeRole === "manager";

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [salesData, productsData] = await Promise.all([
          fetchSales(historyFilter),
          fetchProducts(false),
        ]);
        if (active) {
          setSales(salesData);
          setProducts(productsData);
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
  }, [refreshKey, historyFilter]);

  const matchingProducts = products.filter((p) => {
    const q = scanQuery.trim().toLowerCase();
    if (!q) return true;
    return (
      p.name.toLowerCase().includes(q) ||
      p.sku.toLowerCase().includes(q) ||
      (p.barcode && p.barcode.toLowerCase().includes(q))
    );
  });

  function addToCart(product) {
    if (!product || product.stock_quantity <= 0) {
      setError(`'${product?.name || "Item"}' is out of stock`);
      return;
    }
    setError("");
    setUndoStack((prev) => [...prev, cart]);
    setCart((prev) => {
      const existing = prev.find((item) => item.product_id === product.id);
      if (existing) {
        if (existing.quantity + 1 > product.stock_quantity) {
          setError(`Only ${product.stock_quantity} left for '${product.name}'`);
          return prev;
        }
        return prev.map((item) =>
          item.product_id === product.id
            ? { ...item, quantity: item.quantity + 1 }
            : item
        );
      }
      return [
        ...prev,
        {
          product_id: product.id,
          name: product.name,
          unit_price: Number(product.selling_price),
          max_stock: product.stock_quantity,
          quantity: 1,
        },
      ];
    });
  }

  function updateCartQty(productId, delta) {
    setUndoStack((prev) => [...prev, cart]);
    setCart((prev) =>
      prev
        .map((item) => {
          if (item.product_id !== productId) return item;
          const nextQty = Math.min(item.max_stock, item.quantity + delta);
          return { ...item, quantity: nextQty };
        })
        .filter((item) => item.quantity > 0)
    );
  }

  function handleUndo() {
    if (undoStack.length === 0) return;
    const previous = undoStack[undoStack.length - 1];
    setUndoStack((prev) => prev.slice(0, -1));
    setCart(previous);
  }

  function handleScanKeyDown(event) {
    if (event.key === "Enter") {
      event.preventDefault();
      if (matchingProducts.length > 0) {
        addToCart(matchingProducts[0]);
        setScanQuery("");
      }
    } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
      event.preventDefault();
      handleUndo();
    }
  }

  async function handleCheckout(event) {
    event.preventDefault();
    if (cart.length === 0) return;
    setSubmitting(true);
    setError("");
    setNotice("");
    try {
      const createdSale = await createSale({
        items: cart.map((c) => ({ product_id: c.product_id, quantity: c.quantity })),
        payment_method: paymentMethod,
        customer_name: customerName || "Walk-in",
        idempotency_key: idempotencyKey,
      });
      setCart([]);
      setUndoStack([]);
      setCustomerName("Walk-in");
      setIdempotencyKey(makeKey());
      setSelectedSale(createdSale);
      setSales((prev) => [createdSale, ...prev.filter((s) => s.id !== createdSale.id)]);
      setNotice(
        `Invoice ${createdSale.invoice_number} saved ($${Number(createdSale.total_amount).toFixed(2)}) for ${createdSale.customer_name}.`
      );
      onDataChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleOpenDetail(saleId) {
    setError("");
    try {
      const detail = await fetchSaleDetail(saleId);
      setSelectedSale(detail);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleConfirmVoid(event) {
    event.preventDefault();
    if (!voidTarget) return;
    setError("");
    try {
      await voidSale(voidTarget.id, voidReason);
      setVoidTarget(null);
      setVoidReason("");
      setSelectedSale(null);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  const cartSubtotal = cart.reduce((sum, item) => sum + item.unit_price * item.quantity, 0);
  const cartTax = cartSubtotal * (Number(taxRate || 0) / 100);
  const cartTotal = cartSubtotal + cartTax;
  const completedRevenue = sales
    .filter((s) => s.status === "completed")
    .reduce((sum, s) => sum + Number(s.total_amount), 0);

  return (
    <section className="module-card sales-module">
      <div className="module-header">
        <div>
          <h3>POS Counter &amp; Sales History</h3>
          <p className="module-subtitle">
            Keyboard-first cart (Enter to add, Ctrl/Cmd+Z undo), invoices, void &amp; CSV export
          </p>
        </div>
        <div className="sales-header-actions">
          <span className="badge success">${completedRevenue.toFixed(2)}</span>
          <button type="button" className="mini-btn" onClick={exportSalesCsv}>
            Export CSV
          </button>
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}
      {notice && <div className="module-notice">{notice}</div>}

      <div className="pos-grid">
        <div className="pos-pane">
          <div className="pos-scan-bar">
            <input
              type="search"
              placeholder="Scan barcode, SKU, or product name (press Enter to add)..."
              value={scanQuery}
              onChange={(e) => setScanQuery(e.target.value)}
              onKeyDown={handleScanKeyDown}
            />
            <button
              type="button"
              className="mini-btn"
              disabled={undoStack.length === 0}
              onClick={handleUndo}
            >
              Undo
            </button>
          </div>

          <div className="quick-pick-header">
            <span>Selectable Products ({matchingProducts.length})</span>
            {products.length > 0 && (
              <span className="pick-meta">Click any item to add to cart</span>
            )}
          </div>

          <div className="quick-pick-grid">
            {matchingProducts.length === 0 ? (
              <p className="empty-text">No matching products found.</p>
            ) : (
              matchingProducts.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className="quick-pick-btn"
                  disabled={p.stock_quantity <= 0}
                  onClick={() => addToCart(p)}
                >
                  <span className="pick-name">{p.name}</span>
                  <span className="pick-meta">
                    ${p.selling_price.toFixed(2)} · {p.stock_quantity} left
                  </span>
                </button>
              ))
            )}
          </div>

          <form className="cart-box" onSubmit={handleCheckout}>
            <h4>Cart ({cart.length} line(s))</h4>
            {cart.length === 0 ? (
              <p className="empty-text">Cart is empty. Click an item or press Enter to add.</p>
            ) : (
              <ul className="cart-list">
                {cart.map((item) => (
                  <li key={item.product_id} className="cart-row">
                    <span>
                      <strong>{item.name}</strong> (${item.unit_price.toFixed(2)})
                    </span>
                    <div className="cart-qty-controls">
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => updateCartQty(item.product_id, -1)}
                      >
                        -
                      </button>
                      <span>{item.quantity}</span>
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => updateCartQty(item.product_id, 1)}
                      >
                        +
                      </button>
                      <span className="cart-line-total">
                        ${(item.unit_price * item.quantity).toFixed(2)}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            <div className="cart-totals">
              <span>Subtotal: ${cartSubtotal.toFixed(2)}</span>
              <span>Tax ({Number(taxRate || 0)}%): ${cartTax.toFixed(2)}</span>
              <strong>Total: ${cartTotal.toFixed(2)}</strong>
            </div>

            <div className="cart-checkout-row">
              <select value={paymentMethod} onChange={(e) => setPaymentMethod(e.target.value)}>
                <option value="Cash">Cash</option>
                <option value="Card">Card</option>
                <option value="UPI">UPI</option>
              </select>
              <input
                type="text"
                placeholder="Customer name"
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
              />
              <button
                type="submit"
                className="primary-btn"
                disabled={cart.length === 0 || submitting}
              >
                {submitting ? "Charging..." : `Complete Sale ($${cartTotal.toFixed(2)})`}
              </button>
            </div>
          </form>
        </div>

        <div className="pos-pane">
          <div className="history-filters">
            <input
              type="search"
              placeholder="Search invoice # or customer..."
              value={historyFilter.search}
              onChange={(e) =>
                setHistoryFilter((prev) => ({ ...prev, search: e.target.value }))
              }
            />
            <select
              value={historyFilter.status}
              onChange={(e) =>
                setHistoryFilter((prev) => ({ ...prev, status: e.target.value }))
              }
            >
              <option value="">All statuses</option>
              <option value="completed">completed</option>
              <option value="voided">voided</option>
            </select>
          </div>

          {loading ? (
            <p className="empty-text">Loading sales...</p>
          ) : sales.length === 0 ? (
            <p className="empty-text">No sales recorded yet.</p>
          ) : (
            <ul className="txn-list">
              {sales.map((sale) => (
                <li
                  key={sale.id}
                  className={`txn-item ${sale.status === "voided" ? "voided-item" : ""}`}
                >
                  <div>
                    <strong>{sale.invoice_number}</strong>{" "}
                    <span
                      className={`badge ${sale.status === "voided" ? "danger" : "success"}`}
                    >
                      {sale.status}
                    </span>
                    <div className="txn-meta">
                      {sale.customer_name} · {sale.payment_method} · {sale.items.length} item(s)
                    </div>
                  </div>
                  <div className="txn-right">
                    <span className="txn-amount positive">
                      ${Number(sale.total_amount).toFixed(2)}
                    </span>
                    <button
                      type="button"
                      className="mini-btn"
                      onClick={() => handleOpenDetail(sale.id)}
                    >
                      Detail
                    </button>
                    {canManage && sale.status === "completed" && (
                      <button
                        type="button"
                        className="mini-btn danger"
                        onClick={() => {
                          setVoidTarget(sale);
                          setVoidReason("");
                        }}
                      >
                        Void
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}

          {selectedSale && (
            <div className="sale-detail-box">
              <div className="detail-top">
                <div>
                  <strong>
                    Invoice {selectedSale.invoice_number}
                  </strong>{" "}
                  <span
                    className={`badge ${selectedSale.status === "voided" ? "danger" : "success"}`}
                  >
                    {selectedSale.status}
                  </span>
                </div>
                <div className="detail-actions">
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => window.print()}
                  >
                    Print Invoice
                  </button>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => setSelectedSale(null)}
                  >
                    Close
                  </button>
                </div>
              </div>
              <div className="detail-meta">
                Customer: <strong>{selectedSale.customer_name}</strong> · Payment:{" "}
                <strong>{selectedSale.payment_method}</strong> · Date:{" "}
                {new Date(selectedSale.sold_at).toLocaleString()}
              </div>
              <table className="invoice-items-table">
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>Qty</th>
                    <th>Price</th>
                    <th>Total</th>
                  </tr>
                </thead>
                <tbody>
                  {selectedSale.items.map((item) => (
                    <tr key={item.id}>
                      <td>
                        {item.product_name} <span className="txn-meta">({item.sku})</span>
                      </td>
                      <td>{item.quantity}</td>
                      <td>${Number(item.unit_price).toFixed(2)}</td>
                      <td>
                        <strong>${Number(item.line_total).toFixed(2)}</strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="detail-summary">
                <span>Subtotal: ${Number(selectedSale.subtotal_amount).toFixed(2)}</span>
                <span>
                  Tax ({Number(selectedSale.tax_rate || 0)}%): $
                  {Number(selectedSale.tax_amount).toFixed(2)}
                </span>
                <strong>Total: ${Number(selectedSale.total_amount).toFixed(2)}</strong>
              </div>
              {selectedSale.void_reason && (
                <div className="txn-meta">Void Reason: {selectedSale.void_reason}</div>
              )}
            </div>
          )}

          {voidTarget && (
            <form className="void-dialog" onSubmit={handleConfirmVoid}>
              <strong>Void Invoice {voidTarget.invoice_number}</strong>
              <input
                type="text"
                placeholder="Reason for voiding (required)"
                value={voidReason}
                onChange={(e) => setVoidReason(e.target.value)}
                required
              />
              <div className="void-actions">
                <button type="submit" className="mini-btn danger">
                  Confirm Void
                </button>
                <button
                  type="button"
                  className="mini-btn"
                  onClick={() => setVoidTarget(null)}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </section>
  );
}
