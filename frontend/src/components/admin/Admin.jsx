import { useEffect, useState } from "react";
import {
  fetchAdminOverview,
  grantSupportAccess,
  revokeSupportAccess,
} from "../../api/admin";
import "./Admin.css";

export default function Admin({ refreshKey, onDataChanged }) {
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    business_id: "",
    reason: "",
    duration_minutes: "30",
  });

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await fetchAdminOverview();
        if (active) {
          setOverview(data);
          if (!form.business_id && data.businesses.length > 0) {
            setForm((prev) => ({ ...prev, business_id: String(data.businesses[0].id) }));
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

  async function handleGrant(event) {
    event.preventDefault();
    setError("");
    try {
      await grantSupportAccess({
        business_id: Number(form.business_id),
        reason: form.reason,
        duration_minutes: Number(form.duration_minutes || 30),
      });
      setForm((prev) => ({ ...prev, reason: "" }));
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRevoke(grantId) {
    setError("");
    try {
      await revokeSupportAccess(grantId);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <section className="module-card admin-module">
      <div className="module-header">
        <div>
          <h3>Platform Admin Console</h3>
          <p className="module-subtitle">
            Tenants, telemetry, queue depth, forecast models &amp; audited support access
          </p>
        </div>
        <span className="badge info">Platform Admin</span>
      </div>

      {error && <div className="module-error">{error}</div>}

      {loading && !overview ? (
        <p className="empty-text">Loading platform telemetry...</p>
      ) : (
        overview && (
          <div className="admin-sections">
            <div className="admin-kpi-grid">
              <div className="admin-kpi">
                <span>Tenants</span>
                <strong>{overview.total_businesses}</strong>
              </div>
              <div className="admin-kpi">
                <span>Users</span>
                <strong>{overview.total_users}</strong>
              </div>
              <div className="admin-kpi">
                <span>Queue / Dead-Letter</span>
                <strong>
                  {overview.active_jobs_queue_depth} / {overview.dead_letter_jobs}
                </strong>
              </div>
              <div className="admin-kpi">
                <span>5xx Rate / Avg Latency</span>
                <strong>
                  {overview.error_rate_pct}% · {overview.avg_latency_ms}ms
                </strong>
              </div>
            </div>

            <div className="admin-split">
              <div className="admin-pane">
                <h4>Tenants ({overview.businesses.length})</h4>
                <ul className="admin-list">
                  {overview.businesses.map((b) => (
                    <li key={b.id} className="admin-row">
                      <div>
                        <strong>{b.name}</strong> ({b.slug})
                        <div className="sku-meta">
                          {b.members_count} members · {b.products_count} products · {b.sales_count} sales
                        </div>
                      </div>
                      <span className="badge">{b.currency}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="admin-pane">
                <h4>Support Access (Reason + Expiry + Audit)</h4>
                <form className="support-form" onSubmit={handleGrant}>
                  <select
                    value={form.business_id}
                    onChange={(e) => setForm({ ...form, business_id: e.target.value })}
                    required
                  >
                    {overview.businesses.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name} (#{b.id})
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    placeholder="Reason (min 5 chars)"
                    minLength={5}
                    value={form.reason}
                    onChange={(e) => setForm({ ...form, reason: e.target.value })}
                    required
                  />
                  <input
                    type="number"
                    min="5"
                    max="120"
                    placeholder="Minutes"
                    value={form.duration_minutes}
                    onChange={(e) => setForm({ ...form, duration_minutes: e.target.value })}
                  />
                  <button type="submit" className="primary-btn">
                    Grant Access
                  </button>
                </form>

                <ul className="admin-list">
                  {overview.support_grants.map((g) => (
                    <li key={g.id} className="admin-row">
                      <div>
                        <strong>{g.business_name}</strong>
                        <div className="sku-meta">
                          {g.reason} · Expires: {new Date(g.expires_at).toLocaleString()}
                        </div>
                      </div>
                      {g.revoked_at ? (
                        <span className="badge danger">Revoked</span>
                      ) : (
                        <button
                          type="button"
                          className="mini-btn danger"
                          onClick={() => handleRevoke(g.id)}
                        >
                          Revoke
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        )
      )}
    </section>
  );
}
