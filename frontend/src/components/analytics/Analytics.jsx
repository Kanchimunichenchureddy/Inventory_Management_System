import { useEffect, useState } from "react";
import { exportAnalyticsCsv, fetchAnalyticsReport } from "../../api/analytics";
import "./Analytics.css";

function readUrlState() {
  const params = new URLSearchParams(window.location.search);
  const days = Number(params.get("analytics_days") || 30);
  const preset = params.get("analytics_preset") || "all";
  return {
    days: [7, 30, 90, 365].includes(days) ? days : 30,
    preset,
  };
}

export default function Analytics({ refreshKey, activeRole }) {
  const [urlState, setUrlState] = useState(readUrlState);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const canViewMargin = activeRole === "owner" || activeRole === "manager";
  const effectivePreset =
    urlState.preset === "high_margin" && !canViewMargin ? "all" : urlState.preset;

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (urlState.days !== 30) params.set("analytics_days", String(urlState.days));
    else params.delete("analytics_days");
    if (effectivePreset !== "all") params.set("analytics_preset", effectivePreset);
    else params.delete("analytics_preset");

    const qs = params.toString();
    const nextUrl = qs ? `${window.location.pathname}?${qs}` : window.location.pathname;
    window.history.replaceState(null, "", nextUrl);
  }, [urlState.days, effectivePreset]);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await fetchAnalyticsReport({
          days: urlState.days,
          preset: effectivePreset,
        });
        if (active) setReport(data);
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
  }, [refreshKey, urlState.days, effectivePreset]);

  const maxHeat = Math.max(
    1,
    ...(report?.sales_heatmap || []).map((c) => c.sales_count)
  );

  return (
    <section className="module-card analytics-module">
      <div className="module-header">
        <div>
          <h3>Store Analytics, P&amp;L &amp; Stock Valuation</h3>
          <p className="module-subtitle">
            URL-synced period &amp; presets, category mix, dead stock &amp; sales heatmap
          </p>
        </div>
        <div className="analytics-controls">
          {[7, 30, 90, 365].map((d) => (
            <button
              key={d}
              type="button"
              className={`mini-btn ${urlState.days === d ? "active-period" : ""}`}
              onClick={() => setUrlState((prev) => ({ ...prev, days: d }))}
            >
              {d}d
            </button>
          ))}
          <button
            type="button"
            className="mini-btn"
            onClick={() => exportAnalyticsCsv({ days: urlState.days, preset: effectivePreset })}
          >
            Export CSV
          </button>
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}

      <div className="preset-tabs">
        {[
          { key: "all", label: "All Products" },
          { key: "top_sellers", label: "Top Sellers" },
          { key: "dead_stock", label: `Dead Stock (${report?.stock_valuation?.dead_stock_count ?? 0})` },
          ...(canViewMargin ? [{ key: "high_margin", label: "High Margin" }] : []),
        ].map((tab) => (
          <button
            key={tab.key}
            type="button"
            className={`chip-btn ${effectivePreset === tab.key ? "active-preset" : ""}`}
            onClick={() => setUrlState((prev) => ({ ...prev, preset: tab.key }))}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {loading && !report ? (
        <p className="empty-text">Loading store analytics...</p>
      ) : (
        report && (
          <div className="analytics-sections">
            <div className="analytics-cards">
              {report.pnl && (
                <div className="analytics-panel">
                  <h4>Profit &amp; Loss ({report.currency})</h4>
                  <div className="pnl-rows">
                    <div>
                      <span>Revenue</span>
                      <strong>{Number(report.pnl.revenue).toFixed(2)}</strong>
                    </div>
                    <div>
                      <span>COGS</span>
                      <strong>-{Number(report.pnl.cogs).toFixed(2)}</strong>
                    </div>
                    <div>
                      <span>Gross Profit ({report.pnl.gross_margin_pct}%)</span>
                      <strong>{Number(report.pnl.gross_profit).toFixed(2)}</strong>
                    </div>
                    <div>
                      <span>Operating Expenses</span>
                      <strong>-{Number(report.pnl.total_expenses).toFixed(2)}</strong>
                    </div>
                    <div className="pnl-net">
                      <span>Net Profit</span>
                      <strong>{Number(report.pnl.net_profit).toFixed(2)}</strong>
                    </div>
                  </div>
                </div>
              )}

              <div className="analytics-panel">
                <h4>Stock Valuation</h4>
                <div className="pnl-rows">
                  <div>
                    <span>Total Active Units</span>
                    <strong>{report.stock_valuation.total_units}</strong>
                  </div>
                  <div>
                    <span>Dead Stock SKUs</span>
                    <strong>{report.stock_valuation.dead_stock_count}</strong>
                  </div>
                  {report.stock_valuation.total_cost_value !== null && (
                    <>
                      <div>
                        <span>Inventory Cost Value</span>
                        <strong>
                          {report.currency}{" "}
                          {Number(report.stock_valuation.total_cost_value).toFixed(2)}
                        </strong>
                      </div>
                      <div>
                        <span>Retail Value</span>
                        <strong>
                          {report.currency}{" "}
                          {Number(report.stock_valuation.total_retail_value).toFixed(2)}
                        </strong>
                      </div>
                      <div className="pnl-net">
                        <span>Potential Margin</span>
                        <strong>
                          {report.currency}{" "}
                          {Number(report.stock_valuation.potential_margin).toFixed(2)}
                        </strong>
                      </div>
                    </>
                  )}
                </div>
              </div>

              <div className="analytics-panel">
                <h4>Category Mix</h4>
                {report.category_mix.length === 0 ? (
                  <p className="empty-text">No category sales in this period.</p>
                ) : (
                  <div className="mix-bars">
                    {report.category_mix.map((cat) => (
                      <div key={cat.category} className="mix-row">
                        <div className="mix-label">
                          <span>{cat.category}</span>
                          <span>
                            {cat.units_sold} units ({cat.share_pct}%)
                          </span>
                        </div>
                        <div className="mix-track">
                          <div
                            className="mix-fill"
                            style={{ width: `${Math.max(4, cat.share_pct)}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="analytics-panel">
              <h4>Sales Activity Heatmap (Weekday × Hour)</h4>
              {report.sales_heatmap.length === 0 ? (
                <p className="empty-text">No sales recorded in this period.</p>
              ) : (
                <div className="heatmap-chips">
                  {report.sales_heatmap.map((cell) => {
                    const intensity = Math.max(0.2, cell.sales_count / maxHeat);
                    return (
                      <div
                        key={`${cell.weekday}-${cell.hour}`}
                        className="heat-cell"
                        style={{
                          background: `rgba(22, 163, 74, ${intensity.toFixed(2)})`,
                          color: intensity > 0.55 ? "#ffffff" : "var(--text-primary)",
                        }}
                      >
                        <strong>
                          {cell.weekday} {String(cell.hour).padStart(2, "0")}:00
                        </strong>
                        <span>{cell.sales_count} sale(s)</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="table-wrap">
              <table className="analytics-table">
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>Category</th>
                    <th>Units Sold</th>
                    <th>On Hand</th>
                    {canViewMargin && <th>Revenue</th>}
                    {canViewMargin && <th>Margin</th>}
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {report.product_performance.length === 0 ? (
                    <tr>
                      <td colSpan={canViewMargin ? 7 : 5} className="empty-text">
                        No products match the selected preset.
                      </td>
                    </tr>
                  ) : (
                    report.product_performance.map((item) => (
                      <tr key={item.product_id}>
                        <td>
                          <strong>{item.name}</strong>
                          <div className="sku-meta">{item.sku}</div>
                        </td>
                        <td>{item.category}</td>
                        <td>{item.units_sold}</td>
                        <td>{item.current_stock}</td>
                        {canViewMargin && (
                          <td>
                            {report.currency} {Number(item.revenue || 0).toFixed(2)}
                          </td>
                        )}
                        {canViewMargin && (
                          <td>
                            {report.currency} {Number(item.gross_margin || 0).toFixed(2)} (
                            {item.margin_pct ?? 0}%)
                          </td>
                        )}
                        <td>
                          <span className={`badge ${item.is_dead_stock ? "warning" : "success"}`}>
                            {item.is_dead_stock ? "Dead Stock" : "Active"}
                          </span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )
      )}
    </section>
  );
}
