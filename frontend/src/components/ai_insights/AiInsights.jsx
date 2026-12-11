import { useEffect, useState } from "react";
import {
  askAiAssistant,
  createConversation,
  deleteAiInsight,
  fetchAiInsights,
  fetchAiSummary,
  fetchConversations,
} from "../../api/ai_insights";
import "./AiInsights.css";

const QUICK_PROMPTS = [
  "What should I restock today?",
  "How is my profit and margin?",
  "What does our latest forecast say?",
  "Any open anomalies?",
];

export default function AiInsights({ refreshKey }) {
  const [summary, setSummary] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState("");
  const [insights, setInsights] = useState([]);
  const [prompt, setPrompt] = useState("");
  const [loading, setLoading] = useState(true);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [summaryData, convsData, insightsData] = await Promise.all([
          fetchAiSummary(),
          fetchConversations(),
          fetchAiInsights(activeConvId ? Number(activeConvId) : null),
        ]);
        if (active) {
          setSummary(summaryData);
          setConversations(convsData);
          setInsights(insightsData);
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
  }, [refreshKey, activeConvId]);

  async function handleNewConversation() {
    setError("");
    try {
      const conv = await createConversation(`Chat ${conversations.length + 1}`);
      setConversations((prev) => [conv, ...prev]);
      setActiveConvId(String(conv.id));
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleAsk(text) {
    const query = (text ?? prompt).trim();
    if (!query) return;
    setAsking(true);
    setError("");
    try {
      const created = await askAiAssistant({
        prompt: query,
        insight_type: "assistant_chat",
        conversation_id: activeConvId ? Number(activeConvId) : null,
      });
      setInsights((prev) => [created, ...prev]);
      if (!text) setPrompt("");
    } catch (err) {
      setError(err.message);
    } finally {
      setAsking(false);
    }
  }

  async function handleDelete(insightId) {
    setError("");
    try {
      await deleteAiInsight(insightId);
      setInsights((prev) => prev.filter((item) => item.id !== insightId));
    } catch (err) {
      setError(err.message);
    }
  }

  const showFinance = summary && summary.total_revenue !== null;

  return (
    <section className="module-card ai-module">
      <div className="module-header">
        <div>
          <h3>Grounded AI Store Assistant</h3>
          <p className="module-subtitle">
            Role-filtered tools, citations, number post-check &amp; conversation persistence
          </p>
        </div>
        <div className="ai-header-badges">
          {summary && (
            <>
              <span className="badge info">
                Quota: {summary.quota_used}/{summary.quota_limit}
              </span>
              <span className={`badge ${summary.low_stock_count > 0 ? "danger" : "success"}`}>
                {summary.low_stock_count} low stock
              </span>
            </>
          )}
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}

      {loading && !summary ? (
        <p className="empty-text">Analyzing store metrics...</p>
      ) : (
        summary && (
          <>
            {showFinance ? (
              <div className="ai-kpi-grid">
                <div className="kpi-box">
                  <span className="kpi-label">Revenue</span>
                  <strong className="kpi-value positive">${summary.total_revenue.toFixed(2)}</strong>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Purchases</span>
                  <strong className="kpi-value">${summary.total_purchases.toFixed(2)}</strong>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Expenses</span>
                  <strong className="kpi-value">${summary.total_expenses.toFixed(2)}</strong>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Net Cash</span>
                  <strong className={`kpi-value ${summary.net_profit >= 0 ? "positive" : "negative"}`}>
                    ${summary.net_profit.toFixed(2)}
                  </strong>
                </div>
              </div>
            ) : (
              <div className="ai-kpi-grid">
                <div className="kpi-box">
                  <span className="kpi-label">Catalog Products</span>
                  <strong className="kpi-value">{summary.total_products}</strong>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Low-Stock Alerts</span>
                  <strong className="kpi-value">{summary.low_stock_count}</strong>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Top Seller</span>
                  <strong className="kpi-value">{summary.top_selling_product || "N/A"}</strong>
                </div>
              </div>
            )}

            {summary.reorder_recommendations.length > 0 && (
              <div className="reorder-box">
                <h4>AI Reorder Alerts</h4>
                <ul>
                  {summary.reorder_recommendations.map((rec) => (
                    <li key={rec.product_id}>
                      <strong>{rec.name}</strong> ({rec.current_stock} left / threshold {rec.threshold})
                      {" -> "}Order <strong>{rec.recommended_reorder_qty}</strong> units
                      {rec.estimated_restock_cost !== null
                        ? ` (~$${rec.estimated_restock_cost.toFixed(2)})`
                        : ""}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )
      )}

      <div className="conv-bar">
        <select
          value={activeConvId}
          onChange={(e) => setActiveConvId(e.target.value)}
        >
          <option value="">All conversations</option>
          {conversations.map((c) => (
            <option key={c.id} value={c.id}>
              {c.title} (#{c.id})
            </option>
          ))}
        </select>
        <button type="button" className="mini-btn" onClick={handleNewConversation}>
          + New Chat
        </button>
      </div>

      <div className="quick-prompts">
        {QUICK_PROMPTS.map((q) => (
          <button
            key={q}
            type="button"
            className="chip-btn"
            disabled={asking}
            onClick={() => handleAsk(q)}
          >
            {q}
          </button>
        ))}
      </div>

      <form
        className="ai-form"
        onSubmit={(e) => {
          e.preventDefault();
          handleAsk();
        }}
      >
        <input
          type="text"
          placeholder="Ask grounded assistant about restock, forecasts, anomalies, or profit..."
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          required
        />
        <button type="submit" className="primary-btn" disabled={asking}>
          {asking ? "Thinking..." : "Ask AI"}
        </button>
      </form>

      {insights.length > 0 && (
        <div className="insight-history">
          {insights.map((item) => (
            <div
              key={item.id}
              className={`insight-card ${item.refused ? "refused-card" : ""}`}
            >
              <div className="insight-top">
                <span className="insight-prompt">Q: {item.prompt}</span>
                <div className="insight-badges">
                  {item.refused ? (
                    <span className="badge danger">Refused (Role Policy)</span>
                  ) : (
                    <>
                      {item.numbers_verified && (
                        <span className="badge success">Numbers Verified</span>
                      )}
                      {item.cached && <span className="badge info">Cached</span>}
                    </>
                  )}
                  <button
                    type="button"
                    className="mini-btn danger"
                    onClick={() => handleDelete(item.id)}
                  >
                    Delete
                  </button>
                </div>
              </div>
              <pre className="insight-answer">{item.response}</pre>
              {item.citations && item.citations.length > 0 && (
                <div className="citations-row">
                  {item.citations.map((cit, i) => (
                    <span key={i} className="citation-chip">
                      {cit}
                    </span>
                  ))}
                </div>
              )}
              {item.based_on && <div className="based-on-footer">{item.based_on}</div>}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
