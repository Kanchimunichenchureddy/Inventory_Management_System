import { useEffect, useState } from "react";
import {
  createSupplier,
  deleteSupplier,
  fetchSuppliers,
  paySupplier,
} from "../../api/suppliers";
import "./Suppliers.css";

export default function Suppliers({ refreshKey, onDataChanged }) {
  const [suppliers, setSuppliers] = useState([]);
  const [selected, setSelected] = useState(null);
  const [payAmount, setPayAmount] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    name: "",
    contact_name: "",
    phone: "",
    email: "",
  });

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await fetchSuppliers();
        if (active) {
          setSuppliers(data);
          if (selected) {
            const updated = data.find((s) => s.id === selected.id);
            setSelected(updated || null);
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

  async function handleCreate(event) {
    event.preventDefault();
    setError("");
    try {
      await createSupplier(form);
      setForm({ name: "", contact_name: "", phone: "", email: "" });
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handlePay(event) {
    event.preventDefault();
    if (!selected) return;
    setError("");
    try {
      await paySupplier(selected.id, Number(payAmount));
      setPayAmount("");
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete(supplierId) {
    setError("");
    try {
      await deleteSupplier(supplierId);
      if (selected?.id === supplierId) setSelected(null);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  const totalOwed = suppliers.reduce((sum, s) => sum + Number(s.outstanding_balance), 0);

  return (
    <section className="module-card suppliers-module">
      <div className="module-header">
        <div>
          <h3>Suppliers &amp; Payables</h3>
          <p className="module-subtitle">Manage vendor contacts &amp; outstanding balances</p>
        </div>
        <span className={`badge ${totalOwed > 0 ? "warning" : "success"}`}>
          Owed: ${totalOwed.toFixed(2)}
        </span>
      </div>

      {error && <div className="module-error">{error}</div>}

      <form className="suppliers-form" onSubmit={handleCreate}>
        <input
          type="text"
          placeholder="Supplier name"
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          required
        />
        <input
          type="text"
          placeholder="Contact person"
          value={form.contact_name}
          onChange={(e) => setForm({ ...form, contact_name: e.target.value })}
        />
        <input
          type="text"
          placeholder="Phone"
          value={form.phone}
          onChange={(e) => setForm({ ...form, phone: e.target.value })}
        />
        <input
          type="email"
          placeholder="Email"
          value={form.email}
          onChange={(e) => setForm({ ...form, email: e.target.value })}
        />
        <button type="submit" className="primary-btn">
          + Add Supplier
        </button>
      </form>

      {loading ? (
        <p className="empty-text">Loading suppliers...</p>
      ) : suppliers.length === 0 ? (
        <p className="empty-text">No suppliers added yet.</p>
      ) : (
        <ul className="supplier-list">
          {suppliers.map((s) => (
            <li key={s.id} className="supplier-item">
              <div>
                <strong>{s.name}</strong>
                <div className="supplier-meta">
                  {s.contact_name || "No contact"}
                  {s.phone ? ` · ${s.phone}` : ""} · {s.purchase_count} PO(s)
                </div>
              </div>
              <div className="supplier-right">
                <span className="supplier-balance">
                  ${Number(s.outstanding_balance).toFixed(2)}
                </span>
                <button
                  type="button"
                  className="mini-btn"
                  onClick={() => {
                    setSelected(s);
                    setPayAmount(String(s.outstanding_balance));
                  }}
                >
                  Details
                </button>
                <button
                  type="button"
                  className="mini-btn danger"
                  onClick={() => handleDelete(s.id)}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {selected && (
        <div className="supplier-detail">
          <div className="detail-top">
            <strong>
              {selected.name} — Outstanding: ${Number(selected.outstanding_balance).toFixed(2)}
            </strong>
            <button type="button" className="mini-btn" onClick={() => setSelected(null)}>
              Close
            </button>
          </div>
          <div className="supplier-meta">
            Email: {selected.email || "N/A"} · Phone: {selected.phone || "N/A"}
          </div>
          {Number(selected.outstanding_balance) > 0 && (
            <form className="pay-form" onSubmit={handlePay}>
              <input
                type="number"
                step="0.01"
                min="0.01"
                max={Number(selected.outstanding_balance)}
                value={payAmount}
                onChange={(e) => setPayAmount(e.target.value)}
                placeholder="Payment amount"
                required
              />
              <button type="submit" className="primary-btn">
                Record Payment
              </button>
            </form>
          )}
        </div>
      )}
    </section>
  );
}
