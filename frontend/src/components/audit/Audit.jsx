import { useEffect, useState } from "react";
import { fetchAuditLogs } from "../../api/audit";
import "./Audit.css";

export default function Audit({ refreshKey }) {
  const [logs, setLogs] = useState([]);
  const [entityType, setEntityType] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await fetchAuditLogs({ days: 30, entityType });
        if (active) setLogs(data);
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
  }, [refreshKey, entityType]);

  return (
    <section className="module-card audit-module">
      <div className="module-header">
        <div>
          <h3>Owner Audit Log (Last 30 Days)</h3>
          <p className="module-subtitle">
            Immutable trail of store writes with before/after diffs
          </p>
        </div>
        <select
          className="audit-filter"
          value={entityType}
          onChange={(e) => setEntityType(e.target.value)}
        >
          <option value="">All entities</option>
          <option value="product">product</option>
          <option value="sale">sale</option>
          <option value="purchase">purchase</option>
          <option value="expense">expense</option>
          <option value="business">business</option>
          <option value="business_member">business_member</option>
        </select>
      </div>

      {error && <div className="module-error">{error}</div>}

      {loading ? (
        <p className="empty-text">Loading audit logs...</p>
      ) : logs.length === 0 ? (
        <p className="empty-text">No audit events recorded in the last 30 days.</p>
      ) : (
        <ul className="audit-list">
          {logs.map((entry) => (
            <li key={entry.id} className="audit-item">
              <div className="audit-top">
                <div>
                  <span className="badge info">{entry.action}</span>{" "}
                  <strong>
                    {entry.entity_type}
                    {entry.entity_id ? ` #${entry.entity_id}` : ""}
                  </strong>
                </div>
                <span className="audit-meta">
                  {entry.actor_email} · {new Date(entry.created_at).toLocaleString()}
                </span>
              </div>
              <pre className="audit-diff">{entry.diff_json}</pre>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
