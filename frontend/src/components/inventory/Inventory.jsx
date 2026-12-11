import { useEffect, useState } from "react";
import {
  createStockAdjustment,
  fetchStockLedger,
  fetchStockLevels,
  runReconciliation,
} from "../../api/inventory";
import "./Inventory.css";

export default function Inventory({ refreshKey, activeRole, onDataChanged }) {
  const [levels, setLevels] = useState([]);
  const [ledger, setLedger] = useState([]);
  const [lowStockOnly, setLowStockOnly] = useState(false);
  const [selectedProductId, setSelectedProductId] = useState("");
  const [reconcileReport, setReconcileReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    product_id: "",
    quantity_delta: "",
    reason: "",
  });

  const canWrite = activeRole === "owner" || activeRole === "manager";

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [levelsData, ledgerData] = await Promise.all([
          fetchStockLevels(lowStockOnly),
          fetchStockLedger(selectedProductId ? Number(selectedProductId) : null),
        ]);
        if (active) {
          setLevels(levelsData);
          setLedger(ledgerData);
          if (!form.product_id && levelsData.length > 0) {
            setForm((prev) => ({ ...prev, product_id: String(levelsData[0].product_id) }));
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
  }, [refreshKey, lowStockOnly, selectedProductId]);

  async function handleAdjustment(event) {
    event.preventDefault();
    setError("");
    try {
      await createStockAdjustment({
        product_id: Number(form.product_id),
        quantity_delta: Number(form.quantity_delta),
        reason: form.reason,
      });
      setForm((prev) => ({ ...prev, quantity_delta: "", reason: "" }));
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleReconcile() {
    setError("");
    try {
      const report = await runReconciliation(false);
      setReconcileReport(report);
    } catch (err) {
      setError(err.message);
    }
  }

  const lowCount = levels.filter((lvl) => lvl.is_low_stock).length;

  return (
    <section className="module-card inventory-module">
      <div className="module-header">
        <div>
          <h3>Inventory Ledger &amp; Stock Levels</h3>
          <p className="module-subtitle">
            Append-only movement ledger with running balance &amp; zero-drift reconciliation
          </p>
        </div>
        <div className="inventory-header-actions">
          <span className={`badge ${lowCount > 0 ? "danger" : "success"}`}>
            {lowCount} low stock
          </span>
          {canWrite && (
            <button type="button" className="mini-btn" onClick={handleReconcile}>
              Verify Reconciliation
            </button>
          )}
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}

      {reconcileReport && (
        <div
          className={`reconcile-banner ${
            reconcileReport.drifts_found === 0 ? "clean" : "drift"
          }`}
        >
          Reconciled {reconcileReport.checked_products} product(s):{" "}
          <strong>{reconcileReport.drifts_found} drift(s) found</strong>
        </div>
      )}

      {canWrite && (
        <form className="adjustment-form" onSubmit={handleAdjustment}>
          <select
            value={form.product_id}
            onChange={(e) => setForm({ ...form, product_id: e.target.value })}
            required
            disabled={levels.length === 0}
          >
            {levels.length === 0 ? (
              <option value="">No active products</option>
            ) : (
              levels.map((lvl) => (
                <option key={lvl.product_id} value={lvl.product_id}>
                  {lvl.product_name} (On hand: {lvl.quantity_on_hand} {lvl.unit})
                </option>
              ))
            )}
          </select>
          <input
            type="number"
            placeholder="Delta (+5 or -2)"
            value={form.quantity_delta}
            onChange={(e) => setForm({ ...form, quantity_delta: e.target.value })}
            required
          />
          <input
            type="text"
            placeholder="Reason (e.g. Damaged spoilage, Cycle count)"
            value={form.reason}
            onChange={(e) => setForm({ ...form, reason: e.target.value })}
            required
          />
          <button type="submit" className="primary-btn" disabled={levels.length === 0}>
            Apply Adjustment
          </button>
        </form>
      )}

      <div className="inventory-filters">
        <label className="filter-check">
          <input
            type="checkbox"
            checked={lowStockOnly}
            onChange={(e) => setLowStockOnly(e.target.checked)}
          />
          Show low-stock items only
        </label>
        <select
          value={selectedProductId}
          onChange={(e) => setSelectedProductId(e.target.value)}
        >
          <option value="">All products in ledger</option>
          {levels.map((lvl) => (
            <option key={lvl.product_id} value={lvl.product_id}>
              Ledger: {lvl.product_name}
            </option>
          ))}
        </select>
      </div>

      {loading ? (
        <p className="empty-text">Loading inventory ledger...</p>
      ) : (
        <div className="inventory-grid">
          <div className="inventory-pane">
            <h4>Stock Levels ({levels.length})</h4>
            {levels.length === 0 ? (
              <p className="empty-text">No matching stock levels.</p>
            ) : (
              <ul className="stock-level-list">
                {levels.map((lvl) => (
                  <li key={lvl.id} className="stock-level-item">
                    <div>
                      <strong>{lvl.product_name}</strong>
                      <div className="sku-meta">
                        SKU: {lvl.sku} · Threshold: {lvl.low_stock_threshold}
                      </div>
                    </div>
                    <span className={`stock-pill ${lvl.is_low_stock ? "low" : "ok"}`}>
                      {lvl.quantity_on_hand} {lvl.unit}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="inventory-pane">
            <h4>Movement Ledger ({ledger.length})</h4>
            {ledger.length === 0 ? (
              <p className="empty-text">No stock movements recorded yet.</p>
            ) : (
              <div className="table-wrap ledger-wrap">
                <table className="ledger-table">
                  <thead>
                    <tr>
                      <th>Product</th>
                      <th>Type</th>
                      <th>Delta</th>
                      <th>Balance</th>
                      <th>Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ledger.map((m) => (
                      <tr key={m.id}>
                        <td>{m.product_name || `#${m.product_id}`}</td>
                        <td>
                          <span className="movement-type">{m.movement_type}</span>
                        </td>
                        <td className={m.quantity_delta >= 0 ? "delta-pos" : "delta-neg"}>
                          {m.quantity_delta >= 0 ? `+${m.quantity_delta}` : m.quantity_delta}
                        </td>
                        <td>
                          <strong>{m.balance_after}</strong>
                        </td>
                        <td className="ledger-reason">{m.reason || m.reference_type}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
