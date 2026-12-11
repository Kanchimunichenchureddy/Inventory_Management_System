import { useEffect, useState } from "react";
import { fetchProducts } from "../../api/products";
import {
  cancelPurchase,
  createPurchase,
  fetchPurchases,
  receivePurchase,
} from "../../api/purchases";
import { fetchSuppliers } from "../../api/suppliers";
import "./Purchases.css";

export default function Purchases({ refreshKey, onDataChanged }) {
  const [purchases, setPurchases] = useState([]);
  const [products, setProducts] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [costNotice, setCostNotice] = useState("");
  const [form, setForm] = useState({
    product_id: "",
    supplier_id: "",
    supplier_name: "",
    quantity: "10",
    unit_cost: "",
    is_paid: false,
  });

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [purchasesData, productsData, suppliersData] = await Promise.all([
          fetchPurchases(),
          fetchProducts(),
          fetchSuppliers(),
        ]);
        if (active) {
          setPurchases(purchasesData);
          setProducts(productsData);
          setSuppliers(suppliersData);
          if (!form.product_id && productsData.length > 0) {
            setForm((prev) => ({
              ...prev,
              product_id: String(productsData[0].id),
              unit_cost: String(productsData[0].cost_price),
            }));
          }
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

  async function handleCreate(receiveImmediately) {
    setError("");
    setCostNotice("");
    try {
      const created = await createPurchase({
        product_id: Number(form.product_id),
        supplier_id: form.supplier_id ? Number(form.supplier_id) : null,
        supplier_name: form.supplier_name,
        quantity: Number(form.quantity),
        unit_cost: Number(form.unit_cost),
        is_paid: form.is_paid,
        receive_immediately: receiveImmediately,
      });
      if (created.costs_changed) {
        setCostNotice(
          `Costs changed for ${created.product_name}: $${Number(created.previous_avg_cost).toFixed(2)} -> $${Number(created.new_avg_cost).toFixed(2)}`
        );
      }
      setForm((prev) => ({ ...prev, supplier_name: "", quantity: "10" }));
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleReceive(purchaseId) {
    setError("");
    setCostNotice("");
    try {
      const received = await receivePurchase(purchaseId);
      if (received.costs_changed) {
        setCostNotice(
          `Costs changed for ${received.product_name}: $${Number(received.previous_avg_cost).toFixed(2)} -> $${Number(received.new_avg_cost).toFixed(2)}`
        );
      }
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCancel(purchaseId) {
    setError("");
    setCostNotice("");
    try {
      await cancelPurchase(purchaseId);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  const totalReceived = purchases
    .filter((p) => p.status === "received")
    .reduce((sum, p) => sum + Number(p.total_cost), 0);

  return (
    <section className="module-card purchases-module">
      <div className="module-header">
        <div>
          <h3>Purchases (Draft / Receive / Cancel)</h3>
          <p className="module-subtitle">
            Moving-average cost updates &amp; reversal protection
          </p>
        </div>
        <span className="badge info">${totalReceived.toFixed(2)}</span>
      </div>

      {error && <div className="module-error">{error}</div>}
      {costNotice && <div className="cost-notice">{costNotice}</div>}

      <form
        className="purchases-form"
        onSubmit={(e) => {
          e.preventDefault();
          handleCreate(false);
        }}
      >
        <select
          value={form.product_id}
          onChange={(e) => {
            const selected = products.find((p) => String(p.id) === e.target.value);
            setForm({
              ...form,
              product_id: e.target.value,
              unit_cost: selected ? String(selected.cost_price) : form.unit_cost,
            });
          }}
          required
          disabled={products.length === 0}
        >
          {products.length === 0 ? (
            <option value="">Add a product first</option>
          ) : (
            products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} (Stock: {p.stock_quantity} | Avg: ${p.cost_price.toFixed(2)})
              </option>
            ))
          )}
        </select>

        {suppliers.length > 0 ? (
          <select
            value={form.supplier_id}
            onChange={(e) => setForm({ ...form, supplier_id: e.target.value })}
          >
            <option value="">Custom supplier name...</option>
            {suppliers.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        ) : null}

        {!form.supplier_id && (
          <input
            type="text"
            placeholder="Supplier name"
            value={form.supplier_name}
            onChange={(e) => setForm({ ...form, supplier_name: e.target.value })}
            required={!form.supplier_id}
          />
        )}

        <input
          type="number"
          min="1"
          placeholder="Qty"
          value={form.quantity}
          onChange={(e) => setForm({ ...form, quantity: e.target.value })}
          required
        />

        <input
          type="number"
          step="0.01"
          min="0"
          placeholder="Unit Cost $"
          value={form.unit_cost}
          onChange={(e) => setForm({ ...form, unit_cost: e.target.value })}
          required
        />

        <label className="paid-check">
          <input
            type="checkbox"
            checked={form.is_paid}
            onChange={(e) => setForm({ ...form, is_paid: e.target.checked })}
          />
          Paid upfront
        </label>

        <div className="po-submit-actions">
          <button type="submit" className="mini-btn" disabled={products.length === 0}>
            Save Draft
          </button>
          <button
            type="button"
            className="primary-btn"
            disabled={products.length === 0}
            onClick={() => handleCreate(true)}
          >
            Receive Now
          </button>
        </div>
      </form>

      {loading ? (
        <p className="empty-text">Loading purchases...</p>
      ) : purchases.length === 0 ? (
        <p className="empty-text">No purchase orders yet.</p>
      ) : (
        <ul className="purchase-list">
          {purchases.map((purchase) => (
            <li key={purchase.id} className="purchase-item">
              <div>
                <strong>{purchase.product_name || `Product #${purchase.product_id}`}</strong>{" "}
                <span
                  className={`badge ${
                    purchase.status === "received"
                      ? "success"
                      : purchase.status === "cancelled"
                        ? "danger"
                        : "warning"
                  }`}
                >
                  {purchase.status}
                </span>
                <div className="purchase-meta">
                  {purchase.supplier_name} · {purchase.quantity} × $
                  {Number(purchase.unit_cost).toFixed(2)}
                  {purchase.costs_changed &&
                    ` · Avg cost: $${Number(purchase.previous_avg_cost).toFixed(2)} -> $${Number(purchase.new_avg_cost).toFixed(2)}`}
                </div>
              </div>
              <div className="purchase-right">
                <span className="purchase-amount">${Number(purchase.total_cost).toFixed(2)}</span>
                {purchase.status === "draft" && (
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => handleReceive(purchase.id)}
                  >
                    Receive
                  </button>
                )}
                {purchase.status !== "cancelled" && (
                  <button
                    type="button"
                    className="mini-btn danger"
                    onClick={() => handleCancel(purchase.id)}
                  >
                    Cancel
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
