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
    product_id: "__new__",
    new_name: "",
    new_sku: "",
    new_selling_price: "",
    new_category: "General",
    new_unit: "pcs",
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
          if (form.product_id === "__new__" && productsData.length > 0 && !form.new_name && !form.new_sku) {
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

  const isNewProduct = form.product_id === "__new__";

  async function handleCreate(receiveImmediately) {
    setError("");
    setCostNotice("");
    if (isNewProduct) {
      if (!form.new_name.trim() || !form.new_sku.trim()) {
        setError("Product Name and SKU are required for a new product purchase.");
        return;
      }
      if (form.new_selling_price === "" || Number(form.new_selling_price) < 0) {
        setError("Selling Price is required for a new product purchase.");
        return;
      }
    }
    try {
      const payload = {
        ...(isNewProduct
          ? {
              new_product: {
                name: form.new_name.trim(),
                sku: form.new_sku.trim(),
                selling_price: Number(form.new_selling_price),
                category: form.new_category.trim() || "General",
                unit: form.new_unit.trim() || "pcs",
              },
            }
          : { product_id: Number(form.product_id) }),
        supplier_id: form.supplier_id ? Number(form.supplier_id) : null,
        supplier_name: form.supplier_name,
        quantity: Number(form.quantity),
        unit_cost: Number(form.unit_cost),
        is_paid: form.is_paid,
        receive_immediately: receiveImmediately,
      };
      const created = await createPurchase(payload);
      if (created.costs_changed) {
        setCostNotice(
          `Costs changed for ${created.product_name}: $${Number(created.previous_avg_cost).toFixed(2)} -> $${Number(created.new_avg_cost).toFixed(2)}`
        );
      } else if (receiveImmediately && isNewProduct) {
        setCostNotice(
          `Received '${created.product_name}' (${created.product_sku})! Now visible in Products, Inventory & POS.`
        );
      }
      setForm((prev) => ({
        ...prev,
        new_name: "",
        new_sku: "",
        new_selling_price: "",
        supplier_name: "",
        quantity: "10",
      }));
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
            const val = e.target.value;
            const selected = products.find((p) => String(p.id) === val);
            setForm({
              ...form,
              product_id: val,
              unit_cost: selected ? String(selected.cost_price) : "",
            });
          }}
          required
        >
          <option value="__new__">+ New Product (purchase into catalog)</option>
          {products.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} (Stock: {p.stock_quantity} | Avg: ${p.cost_price.toFixed(2)})
            </option>
          ))}
        </select>

        {isNewProduct && (
          <>
            <input
              type="text"
              placeholder="Product Name *"
              value={form.new_name}
              onChange={(e) => setForm({ ...form, new_name: e.target.value })}
              required
            />
            <input
              type="text"
              placeholder="SKU *"
              value={form.new_sku}
              onChange={(e) => setForm({ ...form, new_sku: e.target.value })}
              required
            />
            <input
              type="number"
              step="0.01"
              min="0"
              placeholder="Selling Price $ *"
              value={form.new_selling_price}
              onChange={(e) => setForm({ ...form, new_selling_price: e.target.value })}
              required
            />
            <input
              type="text"
              placeholder="Category (General)"
              value={form.new_category}
              onChange={(e) => setForm({ ...form, new_category: e.target.value })}
            />
            <input
              type="text"
              placeholder="Unit (pcs)"
              value={form.new_unit}
              onChange={(e) => setForm({ ...form, new_unit: e.target.value })}
            />
          </>
        )}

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
          <button type="submit" className="mini-btn">
            Save Draft
          </button>
          <button
            type="button"
            className="primary-btn"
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
                {purchase.product_is_pending && purchase.status === "draft" && (
                  <span className="badge info">Pending Receipt</span>
                )}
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
