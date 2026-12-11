import { useEffect, useState } from "react";
import {
  fetchForecastAccuracy,
  fetchLatestForecast,
  runForecast,
} from "../../api/forecasts";
import "./Forecasts.css";

export default function Forecasts({ refreshKey, activeRole, onDataChanged }) {
  const [run, setRun] = useState(null);
  const [accuracy, setAccuracy] = useState(null);
  const [selectedProductId, setSelectedProductId] = useState("");
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");

  const canRun = activeRole === "owner" || activeRole === "manager";

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [latestData, accData] = await Promise.all([
          fetchLatestForecast(),
          fetchForecastAccuracy(),
        ]);
        if (active) {
          setRun(latestData);
          setAccuracy(accData);
          if (latestData?.points?.length > 0 && !selectedProductId) {
            setSelectedProductId(String(latestData.points[0].product_id));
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

  async function handleRun() {
    setRunning(true);
    setError("");
    try {
      const created = await runForecast(7);
      setRun(created);
      const accData = await fetchForecastAccuracy();
      setAccuracy(accData);
      if (created.points.length > 0) {
        setSelectedProductId(String(created.points[0].product_id));
      }
      onDataChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  // Group forecast points by product for table + chart
  const byProduct = new Map();
  for (const pt of run?.points || []) {
    if (!byProduct.has(pt.product_id)) {
      byProduct.set(pt.product_id, {
        product_id: pt.product_id,
        product_name: pt.product_name,
        sku: pt.sku,
        points: [],
        total_predicted: 0,
        total_baseline: 0,
      });
    }
    const entry = byProduct.get(pt.product_id);
    entry.points.push(pt);
    entry.total_predicted += pt.predicted_qty;
    entry.total_baseline += pt.baseline_qty;
  }
  const productSummaries = Array.from(byProduct.values());
  const activeProduct =
    productSummaries.find((p) => String(p.product_id) === String(selectedProductId)) ||
    productSummaries[0] ||
    null;

  const maxChartQty = Math.max(
    1,
    ...(activeProduct?.points || []).map((p) => p.upper_bound)
  );

  return (
    <section className="module-card forecasts-module">
      <div className="module-header">
        <div>
          <h3>Demand Forecasting (7-Day Horizon)</h3>
          <p className="module-subtitle">
            Data sufficiency gates, seasonal trend vs. 7d baseline &amp; WAPE backtest
          </p>
        </div>
        <div className="forecast-header-actions">
          {accuracy && accuracy.model_wape !== null && (
            <span className={`badge ${accuracy.beats_baseline ? "success" : "warning"}`}>
              WAPE: {accuracy.model_wape}% (Baseline: {accuracy.baseline_wape}%)
            </span>
          )}
          {canRun && (
            <button type="button" className="primary-btn" disabled={running} onClick={handleRun}>
              {running ? "Forecasting..." : "Run 7-Day Forecast"}
            </button>
          )}
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}

      {run?.is_stale && (
        <div className="stale-banner">
          Forecast may be stale — new sales were recorded after the last run. Re-run to refresh.
        </div>
      )}

      {loading ? (
        <p className="empty-text">Loading demand forecast...</p>
      ) : !run ? (
        <p className="empty-text">
          No forecast runs yet. Click &quot;Run 7-Day Forecast&quot; once sales history is recorded.
        </p>
      ) : (
        <div className="forecast-sections">
          {activeProduct && (
            <div className="forecast-chart-box">
              <div className="forecast-chart-top">
                <strong>7-Day Forecast: {activeProduct.product_name}</strong>
                <select
                  value={activeProduct.product_id}
                  onChange={(e) => setSelectedProductId(e.target.value)}
                >
                  {productSummaries.map((p) => (
                    <option key={p.product_id} value={p.product_id}>
                      {p.product_name} ({p.sku})
                    </option>
                  ))}
                </select>
              </div>

              <div className="forecast-bars">
                {activeProduct.points.map((pt) => {
                  const predH = Math.round((pt.predicted_qty / maxChartQty) * 100);
                  const baseH = Math.round((pt.baseline_qty / maxChartQty) * 100);
                  return (
                    <div
                      key={pt.forecast_date}
                      className="forecast-col"
                      title={`${pt.forecast_date}: Pred ${pt.predicted_qty} [${pt.lower_bound} - ${pt.upper_bound}] | Baseline ${pt.baseline_qty}`}
                    >
                      <div className="forecast-bar-pair">
                        <div className="bar pred-bar" style={{ height: `${Math.max(4, predH)}%` }} />
                        <div className="bar base-bar" style={{ height: `${Math.max(4, baseH)}%` }} />
                      </div>
                      <span className="bar-val">{pt.predicted_qty.toFixed(1)}</span>
                      <span className="bar-date">{String(pt.forecast_date).slice(5)}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <div className="forecast-split">
            <div className="forecast-pane">
              <h4>Eligible Products ({run.eligible_products})</h4>
              {productSummaries.length === 0 ? (
                <p className="empty-text">No products passed the 14-day / 5-sale-day gate yet.</p>
              ) : (
                <div className="table-wrap">
                  <table className="forecast-table">
                    <thead>
                      <tr>
                        <th>Product</th>
                        <th>7d Forecast</th>
                        <th>7d Baseline</th>
                      </tr>
                    </thead>
                    <tbody>
                      {productSummaries.map((p) => (
                        <tr key={p.product_id}>
                          <td>
                            <strong>{p.product_name}</strong>
                            <div className="sku-meta">{p.sku}</div>
                          </td>
                          <td>
                            <strong>{p.total_predicted.toFixed(1)}</strong>
                          </td>
                          <td>{p.total_baseline.toFixed(1)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="forecast-pane">
              <h4>Not Enough Data ({run.insufficient_data_count})</h4>
              {run.exclusions.length === 0 ? (
                <p className="empty-text">All active products passed the data sufficiency gate.</p>
              ) : (
                <ul className="exclusion-list">
                  {run.exclusions.map((ex) => (
                    <li key={ex.product_id} className="exclusion-item">
                      <strong>
                        {ex.product_name} ({ex.sku})
                      </strong>
                      <div className="sku-meta">{ex.reason}</div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
