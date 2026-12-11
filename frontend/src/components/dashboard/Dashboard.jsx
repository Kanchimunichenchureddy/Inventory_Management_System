import { useEffect, useState } from "react";
import { fetchDashboardSummary } from "../../api/dashboard";
import "./Dashboard.css";

function DeltaBadge({ value, invert = false }) {
  if (value === null || value === undefined) {
    return <span className="delta-badge neutral">No prior data</span>;
  }
  const positive = invert ? value <= 0 : value >= 0;
  const sign = value > 0 ? "+" : "";
  return (
    <span className={`delta-badge ${positive ? "up" : "down"}`}>
      {sign}
      {value.toFixed(1)}% vs prev
    </span>
  );
}

export default function Dashboard({ refreshKey }) {
  const [days, setDays] = useState(30);
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await fetchDashboardSummary({ days });
        if (active) setSummary(data);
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
  }, [refreshKey, days]);

  const trend = summary?.daily_trend || [];
  const visibleTrend = trend.slice(-14);
  const maxVal = Math.max(
    1,
    ...visibleTrend.map((d) =>
      Math.max(Number(d.revenue), Number(d.expenses) + Number(d.purchases))
    )
  );

  return (
    <section className="module-card dashboard-module">
      <div className="module-header">
        <div>
          <h3>Executive Store Dashboard</h3>
          <p className="module-subtitle">
            {summary
              ? `${summary.start_date} to ${summary.end_date} · ${summary.sales_count} completed sale(s)`
              : "Live KPIs, period deltas & cashflow trend"}
          </p>
        </div>
        <div className="dash-controls">
          {summary && (
            <span className={`badge ${summary.cache_hit ? "success" : "info"}`}>
              {summary.cache_hit ? "Cache HIT (60s)" : "Live Query"}
            </span>
          )}
          {[7, 30, 90].map((d) => (
            <button
              key={d}
              type="button"
              className={`mini-btn ${days === d ? "active-period" : ""}`}
              onClick={() => setDays(d)}
            >
              {d}d
            </button>
          ))}
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}

      {loading && !summary ? (
        <p className="empty-text">Computing store dashboard...</p>
      ) : (
        summary && (
          <>
            <div className="dash-kpi-grid">
              <div className="dash-kpi">
                <span className="kpi-label">Revenue</span>
                <strong className="kpi-val positive">
                  {summary.currency} {Number(summary.revenue).toFixed(2)}
                </strong>
                <DeltaBadge value={summary.revenue_delta_pct} />
              </div>

              <div className="dash-kpi">
                <span className="kpi-label">Gross Profit (Rev - COGS)</span>
                <strong className="kpi-val">
                  {summary.currency} {Number(summary.gross_profit).toFixed(2)}
                </strong>
                <span className="kpi-sub">
                  COGS: {summary.currency} {Number(summary.cogs).toFixed(2)}
                </span>
              </div>

              <div className="dash-kpi">
                <span className="kpi-label">Operating Expenses</span>
                <strong className="kpi-val warning">
                  {summary.currency} {Number(summary.expenses_total).toFixed(2)}
                </strong>
                <DeltaBadge value={summary.expenses_delta_pct} invert />
              </div>

              <div className="dash-kpi">
                <span className="kpi-label">Net Cash Flow</span>
                <strong
                  className={`kpi-val ${
                    Number(summary.net_cash_flow) >= 0 ? "positive" : "negative"
                  }`}
                >
                  {summary.currency} {Number(summary.net_cash_flow).toFixed(2)}
                </strong>
                <span className="kpi-sub">
                  Payables: {summary.currency} {Number(summary.outstanding_payables).toFixed(2)}
                </span>
              </div>
            </div>

            <div className="trend-chart-box">
              <div className="trend-header">
                <strong>Daily Revenue vs. Spend (Last {visibleTrend.length} day(s))</strong>
                <div className="trend-legend">
                  <span className="legend-dot rev" /> Revenue
                  <span className="legend-dot spend" /> Purchases + Expenses
                </div>
              </div>
              <div className="trend-bars">
                {visibleTrend.map((point) => {
                  const revH = Math.round((Number(point.revenue) / maxVal) * 100);
                  const spend = Number(point.purchases) + Number(point.expenses);
                  const spendH = Math.round((spend / maxVal) * 100);
                  return (
                    <div key={point.date} className="trend-col" title={`${point.date}: Rev $${point.revenue} | Spend $${spend.toFixed(2)}`}>
                      <div className="bar-pair">
                        <div className="bar rev-bar" style={{ height: `${Math.max(4, revH)}%` }} />
                        <div className="bar spend-bar" style={{ height: `${Math.max(4, spendH)}%` }} />
                      </div>
                      <span className="bar-date">{String(point.date).slice(5)}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </>
        )
      )}
    </section>
  );
}
