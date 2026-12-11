import { useEffect, useState } from "react";
import {
  acknowledgeAnomaly,
  fetchAnomalies,
  runAnomalyDetection,
} from "../../api/anomalies";
import "./Anomalies.css";

export default function Anomalies({ refreshKey, onDataChanged }) {
  const [alerts, setAlerts] = useState([]);
  const [statusFilter, setStatusFilter] = useState("all");
  const [scanMeta, setScanMeta] = useState(null);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await fetchAnomalies(statusFilter);
        if (active) setAlerts(data);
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
  }, [refreshKey, statusFilter]);

  async function handleScan() {
    setScanning(true);
    setError("");
    try {
      const res = await runAnomalyDetection();
      setScanMeta(res);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setScanning(false);
    }
  }

  async function handleAck(anomalyId) {
    setError("");
    try {
      await acknowledgeAnomaly(anomalyId);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  const openCount = alerts.filter((a) => a.status === "open").length;

  return (
    <section className="module-card anomalies-module">
      <div className="module-header">
        <div>
          <h3>Anomaly Detection (Robust Z-Score)</h3>
          <p className="module-subtitle">
            Detects expense spikes &amp; revenue drops with dedupe upsert &amp; acknowledgement
          </p>
        </div>
        <div className="anomaly-header-actions">
          <span className={`badge ${openCount > 0 ? "danger" : "success"}`}>
            {openCount} open
          </span>
          <select
            className="anomaly-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="all">All</option>
            <option value="open">Open</option>
            <option value="acknowledged">Acknowledged</option>
          </select>
          <button type="button" className="primary-btn" disabled={scanning} onClick={handleScan}>
            {scanning ? "Scanning..." : "Scan Anomalies"}
          </button>
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}

      {scanMeta && (
        <div className="scan-summary">
          Scan complete: {scanMeta.detected_new} new, {scanMeta.updated_existing} updated.
          {(scanMeta.warm_up_expenses || scanMeta.warm_up_revenue) &&
            " (Warm-up active: requires >= 8 days of data for full coverage.)"}
        </div>
      )}

      {loading ? (
        <p className="empty-text">Loading anomaly alerts...</p>
      ) : alerts.length === 0 ? (
        <p className="empty-text">
          No anomalies detected. Click &quot;Scan Anomalies&quot; once at least 8 days of store history exist.
        </p>
      ) : (
        <ul className="anomaly-list">
          {alerts.map((alert) => (
            <li key={alert.id} className={`anomaly-card ${alert.status}`}>
              <div className="anomaly-top">
                <div className="anomaly-tags">
                  <span
                    className={`badge ${
                      alert.severity === "critical" || alert.severity === "high"
                        ? "danger"
                        : "warning"
                    }`}
                  >
                    {alert.severity}
                  </span>
                  <strong>{alert.anomaly_type.replace("_", " ")}</strong>
                  <span className="badge info">z = {alert.robust_z_score}</span>
                </div>
                <div className="anomaly-actions">
                  <span className="badge">{alert.status}</span>
                  {alert.status === "open" && (
                    <button
                      type="button"
                      className="mini-btn"
                      onClick={() => handleAck(alert.id)}
                    >
                      Acknowledge
                    </button>
                  )}
                </div>
              </div>
              <p className="anomaly-explanation">{alert.explanation}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
