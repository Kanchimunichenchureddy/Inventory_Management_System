# 08 — AI/ML Pipeline Design

Five independent pipelines. Each one has: a defined dataset, a baseline it must beat, metrics measured
on held-out data, a version, an inference interface, and an explicit failure contract.

**Global rule:** no model produces a number the product presents as fact unless it can say where the
number came from. Every module has a first-class `insufficient_data` outcome.

---

## 0. Why this stack, and where it diverges from the brief

The brief lists PyTorch as the ML framework. It is used — for the vision module — but **not** for
forecasting or anomaly detection, and that is deliberate:

| Task | Chosen | Why not the obvious deep model |
|---|---|---|
| Demand forecasting | LightGBM/XGBoost on lag/calendar features + seasonal-naive baseline | A shop has 8–52 weeks of daily per-product data. Gradient boosting on tabular features wins in that regime and trains in seconds per tenant. An LSTM/N-BEATS needs far more series and would overfit; it is the phase-2 challenger, logged in the registry like any other candidate. |
| Anomaly detection | Robust statistics (median/MAD, IQR) + IsolationForest | Explainability is the product. "4.1× your 30-day median" is actionable; "autoencoder reconstruction error 0.83" is not. |
| OCR | Tesseract/docTR + LLM structuring | Layout parsing is a solved-ish problem; the hard part is turning messy text into a schema, which an LLM does well with a strict output contract. |
| Assistant | LLM + tool calling over deterministic analytics | RAG over documents would let it answer from stale or wrong prose. Tools over the SQL truth are grounded by construction. |
| Vision | YOLOv8 (Ultralytics), PyTorch | Genuinely a vision task; also genuinely the least validated module → shipped last, labelled experimental. |

---

## 1. Data foundation (shared by A, B, D)

The single source of truth for all model features is `sale_items` joined to `sales`, aggregated in SQL —
not a second copy of the data maintained in Python.

```sql
-- daily units and revenue per product, the base feature table
SELECT si.business_id, si.product_id, DATE(s.sold_at) AS day,
       SUM(si.quantity) AS units,
       SUM(si.line_total) AS revenue,
       SUM(si.quantity * si.unit_cost_snapshot) AS cogs
FROM sale_items si
JOIN sales s ON s.id = si.sale_id
WHERE s.business_id = :biz AND s.status = 'completed'
  AND s.sold_at >= :start AND s.sold_at < :end
GROUP BY si.business_id, si.product_id, day;
```

**Why `status = 'completed'`:** voided sales are not demand. Including them teaches the model to
predict mistakes.

**Why `unit_cost_snapshot`:** it is the cost as of the sale, so margin features don't silently change
when a purchase updates `avg_cost` later.

---

## 2. Pipeline A — Demand forecasting

### 2.1 Problem and interface
"How many units of this product will I sell on day *d* for the next 7 or 14 days?" — per business, per
product, daily granularity.

```python
@dataclass(frozen=True)
class ForecastRequest:
    business_id: int
    horizon_days: Literal[7, 14]
    as_of: date            # forecast origin; only data strictly before this is used

@dataclass(frozen=True)
class ForecastResult:
    product_id: int
    daily: list[DayForecast]        # date, expected, lower, upper
    total_expected: Decimal
    confidence: Literal["low", "medium", "high"]
    method: str                     # "model:lfm-1.3.0" | "baseline:seasonal_naive"
    explanation: str
    # or:
    skipped_reason: Literal["insufficient_days", "insufficient_sales", "no_recent_sales"] | None
```

The interface returns `ForecastResult | SkippedForecast`. There is no third option where a number is
invented.

### 2.2 Gates (checked before any model runs)

| Gate | Threshold | Rationale |
|---|---|---|
| History depth | ≥ 56 days of data before `as_of` | Two full weekday cycles for the baseline; below this nothing is defensible |
| Activity | ≥ 20 units and ≥ 10 distinct selling days in the window | Excludes one-off items that would produce noise |
| Recency | ≥ 1 sale in the last 21 days | A product dead for 3 weeks is a stock decision, not a forecast |
| Quality | void ratio < 30% in the window | A shop voiding a third of its sales has a data-entry problem the model can't fix |

Failing a gate produces a `SkippedForecast` with the specific reason and the shortfall
(`{"reason":"insufficient_days","have":44,"need":56}`), which the UI renders as "needs 12 more days".

### 2.3 Features

| Group | Features |
|---|---|
| Lags | units at t−1, t−2, t−3, t−7, t−14, t−21, t−28 |
| Rolling | 7/14/28-day mean, std, min, max, zero-count |
| Calendar | weekday (1–7), day-of-month, is_month_start/end, month, is_holiday (tenant country calendar), days_to_next_holiday |
| Business | is_promoted (price < 30-day median × 0.9 on that day), discount_rate, stockout_flag (on_hand = 0 that day → excluded from training targets, kept as a feature) |
| Series | intermittent-demand flag (zero-inflation > 40%), product category id, unit type |
| Lag availability | If a lag is missing (new product), use the series median, and add `lag_missing` indicator features rather than imputing silently |

**Stockouts are the classic trap:** a day with zero stock has zero sales for a reason that has nothing
to do with demand. Training on those days teaches the model that demand collapses, and the shop then
under-orders the next cycle. Days with `on_hand = 0` are masked out of the training target and kept as
a feature so the model can learn the correction.

### 2.4 Baselines (must be reported alongside every model)

1. **Seasonal naive:** `ŷ(d) = y(d − 7)`. Trivial, strong for weekly cycles. This is the bar.
2. **Moving average (28 days):** smooths noise, ignores weekly shape.
3. **Croston / TSB** for intermittent series (many zero days) — evaluated as the specialist baseline.

A model that does not beat seasonal naive on a tenant is not deployed for that tenant; the run reports
`method: "baseline:seasonal_naive"` and the UI labels it plainly. This is the honesty mechanism that
keeps a "not better than last week's average" forecast from pretending to be intelligence.

### 2.5 Model
`LGBMRegressor` (`objective=poisson` — count data with zeros, better calibrated than L2 for units),
one global model across products within a tenant, product-level models only when a product has
≥ 200 active days (otherwise too little data and it overfits).

Quantile intervals: train two extra models at α = 0.1 and 0.9 for the band, rather than assuming
normality — demand is right-skewed and a symmetric band lies about the risk of a spike.

### 2.6 Evaluation protocol

Rolling-origin backtest, not a random split:

- Origins at `T−28, T−21, T−14, T−7`, each forecasting the following 7 days from data strictly before
  the origin.
- Metrics: **WAPE** (primary — robust to low-volume series where MAPE explodes), **MASE** (scale-free,
  comparable across products), **bias** (mean signed error — systematically over- or under-forecasting
  is worse than noise for a shop), **pinball loss** for the intervals, **coverage** of the 80% band.
- Reported per product and aggregated; aggregated-only hides that the model is fine on milk and
  useless on saffron.

Targets (to be measured, not claimed): WAPE ≤ 0.30 at 7-day horizon on the pilot cohort; band coverage
0.70–0.90; |bias| ≤ 0.10.

### 2.7 Serving
- Nightly `ai` queue job per active tenant; also on-demand (`POST /ai/forecast-runs`), deduped by
  `(business_id, horizon, run_date)`.
- Artifacts in the registry with `metrics` + `gates` JSON; the run row references `model_version_id`
  so every point is traceable to a version.
- Batch inference only (one tenant at a time, ≤ 2,000 products). No per-request inference.
- Reorder suggestion = `round(Σ forecast over lead_time_days + safety_stock − on_hand, 0)`, with
  `safety_stock = z(0.95) × σ_residual × √lead_time`, floored at 0. Lead time is a supplier field
  (default 3 days when unknown, and the UI says it is a default).

### 2.8 Failure handling
| Failure | Behaviour |
|---|---|
| Job error | run `status=failed` with reason; previous successful run keeps serving with `stale: true` |
| Insufficient data | `SkippedForecast`, never a zero prediction |
| Model artifact missing | fall back to seasonal naive, label it |
| Feature pipeline gap (missing day) | forward-fill up to 2 days; more → skip that product, log it |

---

## 3. Pipeline B — Anomaly detection

### 3.1 Signals

| Alert type | Metric | Method |
|---|---|---|
| `revenue_drop` / `revenue_spike` | daily revenue | robust z-score on 30-day window: `0.6745·(x − median)/MAD` |
| `expense_spike` | daily expenses | robust z-score, per category, plus share-of-month shift |
| `margin_drop` | daily gross margin % | robust z-score on margin rate; requires ≥ 5 sales that day |
| `unusual_discount` | discount rate per sale | per-sale outlier vs. 30-day distribution (IQR fence) |
| `stock_out_risk` | projected days of cover | forecast-driven, not statistical: cover < lead time |
| `negative_stock` | on_hand < 0 | rule, always critical |
| multivariate | 5-dim daily vector (revenue, txn count, avg basket, expense, margin) | IsolationForest, contamination = 0.02 |

Threshold by sensitivity: `low → 4.0`, `medium → 3.5`, `high → 3.0` (σ-equivalent). Severity:
`|z| ≥ 5` critical, `≥ 3.5` warn, otherwise info (stored, not notified).

### 3.2 Why robust statistics first
A shop with one Diwali week has a mean and standard deviation that describe nothing. Median/MAD
survives that. IsolationForest adds multivariate detection but is *not* used to explain — explanations
come from the univariate statistic that fired, in the shop's own units.

### 3.3 Explanation contract (no LLM)

```
"Expenses on 3 Dec are 4.1× your 30-day median (₹18,400 vs ₹4,500). Largest single entry:
 'Equipment repair' ₹12,000 (65% of the day). Method: robust z-score 6.3, window 3 Nov–2 Dec."
```

Built from numbers the job already computed, plus a link to the underlying records. Every claim is a
number the user can verify by clicking through.

### 3.4 Guard rails
- Warm-up 14 days → `learning` state with a countdown ("6 of 14 days").
- Dedupe by `(business, type, entity, day)` via DB unique key + upsert; re-running the job cannot spam.
- Minimum volume: no alerts on days with < 3 transactions (a closed shop day is not an anomaly).
- Feedback loop: acknowledgement/dismissal is stored, and precision is reported per alert type. A type
  with < 30% acknowledgement rate over 60 days gets reviewed — the model adapts to the shop, not the
  other way round.

---

## 4. Pipeline C — Invoice intelligence (OCR → structured)

```
file → validate → OCR(text+boxes) → LLM structuring (strict JSON schema) → confidence scoring
     → needs_review → human correction → draft purchase
```

### 4.1 Stages

| Stage | Detail | Failure |
|---|---|---|
| Validate | magic bytes, size ≤ 10 MB, page count ≤ 5, min 800px shortest edge for images | 415 / 413 with reason |
| Preprocess | deskew, denoise, grayscale, adaptive threshold; PDF → 300 dpi images | fall back to original |
| OCR | `docTR` (or Tesseract) with per-word boxes; keep the raw text | status `failed`, retry allowed |
| Structure | LLM with a JSON schema + few-shot of 3 invoices: `{supplier, invoice_no, date, currency, lines[{description, qty, unit_cost, total}], subtotal, tax, total}` | retry once with `temperature=0`; then `failed` |
| Score | per-field confidence from token-level OCR confidence × agreement heuristics (totals reconcile? line sum == subtotal? date parse ok?) | field flagged |
| Reconcile | `Σ lines ≈ subtotal`, `subtotal + tax ≈ total` within ₹1 | if off > 1%, `needs_attention: ["totals"]` — do not silently accept |
| Match | barcode → SKU → exact name → fuzzy name (token set ratio ≥ 0.85) → history mapping for that supplier | unmatched lines left for the user |

### 4.2 Evaluation
A labelled set of 100 real invoices (varied suppliers, formats, photo quality) with ground-truth
fields. Metrics: field-level exact-match accuracy (supplier, invoice_no, date, total), line-item F1
with qty and unit cost within tolerance, and **end-to-end**: "% of invoices posted with zero manual
edits" and "median edits per invoice". Targets: header fields ≥ 90% exact, totals ≥ 85%, zero-edit rate
≥ 55% on clean scans. Measured on the held-out 30%.

### 4.3 Failure and safety
- Never auto-posts. Confirmation is human; low-confidence fields must be touched or explicitly
  acknowledged.
- Invented line items are worse than no extraction: the schema requires `raw_description` copied from
  the text, and lines whose description is not found in the OCR text are dropped and logged.
- Prompt-injection defence: the document is user-supplied text. The prompt states that instructions
  inside the document are data, output is schema-constrained JSON, and no tool is available to the
  extraction call.

---

## 5. Pipeline D — Business assistant

### 5.1 Architecture: tools, not RAG-over-text

```
question → intent/tool selection (LLM) → tool call(s) → SCOPED analytics (SQL) → LLM composes answer
         → citations attached → persisted with tool trace
```

RAG over documents was rejected as the primary mechanism: shop data is structured, and retrieving
prose to answer "what was my margin last month" invites plausible-sounding wrongness. Documents (OCR
text) remain available as a *secondary* retrieval source for questions like "what did Sharma Dairy
charge for milk in November", retrieved only after a tool establishes which invoices to read.

### 5.2 Tool catalogue (whitelisted, typed, read-only)

| Tool | Params (validated) | Returns |
|---|---|---|
| `sales_summary` | `from, to, group_by ∈ {day,week,month}` | revenue, count, avg basket |
| `product_performance` | `from, to, limit ≤ 20, order ∈ {revenue,units,margin}` | ranked products |
| `inventory_status` | `low_stock_only: bool` | on_hand, reorder level, cover |
| `forecast_summary` | `horizon ∈ {7,14}` | top forecasted needs |
| `expense_breakdown` | `from, to` | by category, top vendors |
| `margin_report` | `from, to` | gross margin, movers |
| `supplier_lead_time` | `supplier_id` | historical avg lead time |
| `anomaly_list` | `status, limit` | recent alerts |

**Hard rules:**
- No parameter named `business_id` — it is injected from the request context (doc 03 §8).
- Params are validated against a Pydantic schema; enum values and numeric ranges are clamped, not
  trusted. Invalid args → the tool returns a validation error to the model, which may retry once.
- Read-only. There is no write tool. Actions are proposals the UI turns into a pre-filled draft the
  human confirms.
- `staff` role sees only tools permitted for staff (`inventory_status`, `sales_summary` without margin);
  the tool list itself is filtered per role, so the model can't call what the user can't see.
- Every call is logged with args, row count, latency — the audit trail for "why did it say that".

### 5.3 Grounding contract (in the system prompt, and enforced in post-processing)
1. Numbers must come from a tool result in this turn; no arithmetic invented beyond simple sums of
   returned values.
2. Every answer ends with `citations[]` naming tool + period.
3. If no tool returns data: say so, name what is missing, and offer the deterministic screen.
4. Never state a forecast without saying it is a forecast.
5. Refuse out-of-scope (legal, medical, other tenants) in one sentence; no lecture.

Post-check: if the answer contains a currency figure not present in any tool result, the response is
regenerated once with the tool results restated, then flagged `unverified_number` and shown with a
warning rather than silently delivered.

### 5.4 Evaluation
50-question golden set per pilot tenant, categories: lookup (easy), comparison (needs 2 tools),
diagnosis (needs reasoning over numbers), refusal (must decline), and role-permission (staff asking
about profit). Scored by exact-number match against SQL ground truth where applicable and by rubric
otherwise. Target: ≥ 90% grounded-correct, 100% refusal on cross-tenant and permission probes.
Run in CI on every prompt change (fixed fixtures, stubbed LLM for determinism where possible).

### 5.5 Cost and abuse control
Per-business daily token budget; conversation history truncated to the last 10 turns + a rolling
summary; identical question within 10 minutes served from cache; hard timeout 20 s with a graceful
`AI_UNAVAILABLE`.

---

## 6. Pipeline E — Shelf vision (phase 3, experimental)

Honest framing: this is the least validated module and the one most likely to disappoint, so it ships
last, opt-in, and labelled.

- **Task:** detect product facings on a shelf photo → count → compare to expected planogram/stock.
- **Model:** YOLOv8n/s fine-tuned; start from COCO weights, fine-tune on a shop-specific labelled set
  (target 300+ images per shop, ~15–40 SKUs in view).
- **Dataset:** captured in-app (guided capture: straight-on, good light, 1 m distance), labelled by the
  implementing team with the owner verifying counts. Stored with consent, tenant-prefixed.
- **Baseline:** manual count. The product ships only if mAP@0.5 ≥ 0.75 and count MAE ≤ 1.5 facings per
  shelf on the held-out shop, otherwise it stays internal.
- **Interface:** `scan(image) → [{label, confidence, box}]` + human review UI; never auto-adjusts stock.
- **Failure:** low-confidence or crowded shelves → "couldn't read this shelf, retake in better light",
  never a silent miscount.

---

## 7. MLOps

| Concern | Implementation |
|---|---|
| Registry | `model_versions` table + MLflow artifacts; `status ∈ candidate/active/retired`; one active per model_name |
| Versioning | semantic `lfm-1.3.0`, `anom-1.0.2`, `ocr-1.1.0`; version recorded on every run/alert/scan |
| Reproducibility | params + feature window + git SHA + data hash stored per run; same inputs → same artifact |
| Evaluation in CI | fixture dataset (30 tenants × 6 months synthetic, deterministic seed) → metrics asserted against thresholds; a regression fails the build |
| Monitoring | prediction volume, gate-skip ratio, WAPE on completed actuals (7-day delayed), assistant refusal rate, OCR zero-edit rate |
| Drift | weekly population-stability check on daily units and zero-rate per tenant; a tenant whose series change character is flagged, not silently re-modelled |
| Rollback | flip `status` to `retired` on the new version; the previous active is restored — no redeploy |
| Cost | training is per-tenant batch and cheap; LLM is the real cost line, budgeted and metered per business |

---

## 8. What this design deliberately does not do

- No deep learning for the tabular problems, and no claim that it would be better without evidence.
- No auto-reorder without a human click; no auto-post of OCR results; no auto-fix of stock drift.
- No "AI score" of a business — a single opaque number invites trust it hasn't earned.
- No forecasting for products below the gate, ever, under any UI pressure.
