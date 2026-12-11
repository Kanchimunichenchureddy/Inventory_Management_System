# 01 — Software Requirements Specification

ShopSight AI · v0.1 draft for review

---

## 1. Purpose and problem statement

A small shop — grocery, pharmacy, hardware, boutique, café — typically runs on a paper notebook, a
spreadsheet, or WhatsApp orders. The owner knows the business intuitively but cannot answer, on a
Tuesday morning, four questions that decide whether the month is profitable:

1. **What is actually selling, and what is dead stock sitting on my shelf?**
2. **What will I run out of next week, and how much should I order?**
3. **Where did my money go — margin leakage, odd expenses, discounts I did not sanction?**
4. **Is the number in the notebook even right?**

ShopSight AI is a multi-tenant web application that answers those four questions using the shop's own
transaction data, and adds AI assistance only where it is *grounded in that data* and *measurable*.

### 1.1 Non-goals (v1)

Stated explicitly so scope does not creep:

- **Not** an accounting package. No double-entry ledger, no tax filing, no bank reconciliation.
- **Not** an e-commerce storefront. No customer-facing checkout.
- **Not** multi-currency. One currency per business, fixed at creation.
- **Not** payroll, CRM pipelines, or manufacturing/BOM.
- **Not** offline-first. The app requires connectivity; it is responsive, not a PWA with sync.
- Shelf-vision (YOLO) is designed (doc 08 §5) but scheduled last and may ship as
  "experimental, opt-in" rather than a core feature.

---

## 2. Scope of v1

Fourteen modules, implemented in the order in `11-roadmap.md`:

| # | Module | Core value |
|---|--------|-----------|
| M1 | Authentication & authorization | Identity, sessions, roles |
| M2 | Business profile & membership | Tenant creation, team, settings |
| M3 | Categories & products | The catalogue everything else references |
| M4 | Inventory & stock movements | Trustworthy balances, auditable movements |
| M5 | Sales & sales items | Fast counter data entry, correct totals |
| M6 | Suppliers & purchases | Restocking with real landed cost |
| M7 | Expenses | Where the money goes |
| M8 | Dashboard & analytics | "How am I doing" in one screen |
| M9 | AI demand forecasting | 7–14 day per-product demand |
| M10 | AI anomaly detection | Detect margin/expense/volume anomalies |
| M11 | Invoice upload & OCR | Supplier invoice → verified purchase |
| M12 | AI business assistant | Grounded Q&A over the shop's own numbers |
| M13 | Notifications & audit logs | Alerts, and who did what |
| M14 | Platform administration | Tenant lifecycle, model registry, ops |

---

## 3. Actors

| Actor | Description | Default permissions |
|---|---|---|
| **Visitor** | Unauthenticated | Register, log in, reset password |
| **Business Owner** | Created the business or was promoted | Everything inside their business, incl. members, billing of AI quota, deletion |
| **Manager** (staff variant) | Trusted employee | Operate catalogue, sales, purchases, expenses, upload invoices; **cannot** manage members, settings, or delete |
| **Staff** | Counter/warehouse | Record sales, view products & stock; **cannot** see cost/price, expenses, profit, or AI financial panels |
| **Platform Admin** | ShopSight operator | Tenant lifecycle, platform metrics, support read-only access (audited, time-boxed), model deployments. **No** write access to a tenant's business data |

Edge case handled explicitly: a user may belong to **several businesses** (owner of two shops). All
tenant-scoped endpoints take the active business from an explicit path or header, never from
"the user's only business".

---

## 4. Functional requirements

IDs are stable and are referenced by the API spec, test plan and roadmap. `[M-n]` = module.
Priority: **P0** = v1 must ship; **P1** = v1 preferred; **P2** = after v1.

### M1 Authentication & authorization
- **FR-AUTH-01 (P0)** Register with email + password; password ≥ 10 chars, checked against a common
  password list; stored with Argon2id.
- **FR-AUTH-02 (P0)** Log in, receive access token (15 min) + refresh token (7 days, rotated on use,
  reuse-detection revokes the whole family).
- **FR-AUTH-03 (P0)** Log out revokes the current refresh family server-side.
- **FR-AUTH-04 (P0)** Password reset by single-use, 30-minute, hashed token delivered by email.
- **FR-AUTH-05 (P0)** Every authenticated request is authorized against
  (business, role, permission) before any service code runs.
- **FR-AUTH-06 (P1)** Rate-limit login (5 failures / 15 min / IP+email) and registration.
- **FR-AUTH-07 (P2)** TOTP two-factor for owners.

### M2 Business profile & membership
- **FR-BIZ-01 (P0)** An authenticated user creates a business (name, currency, timezone, optional
  address/phone/logo) and becomes its `owner` member in the same transaction.
- **FR-BIZ-02 (P0)** Owner invites members by email with a role; invitation is a token, expires in
  7 days, single use.
- **FR-BIZ-03 (P0)** Owner changes a member's role, deactivates a member; a business must always
  retain ≥ 1 active owner (enforced in service + DB trigger-free check inside transaction).
- **FR-BIZ-04 (P0)** Business settings: low-stock threshold default, receipt footer, forecast
  horizon (7/14), anomaly sensitivity (low/medium/high), AI features on/off.
- **FR-BIZ-05 (P1)** Owner can close (deactivate) a business; data retained read-only for 90 days.

### M3 Categories & products
- **FR-CAT-01 (P0)** CRUD categories, max depth 3, unique name per (business, parent).
- **FR-PRD-01 (P0)** CRUD products with SKU, barcode, name, category, unit, cost price, selling
  price, reorder level, tax rate, image, active flag.
- **FR-PRD-02 (P0)** SKU unique per business; barcode unique per business when present.
- **FR-PRD-03 (P0)** Search + filter (category, active, low stock) with pagination.
- **FR-PRD-04 (P1)** Bulk CSV import with per-row validation report (dry-run then commit).
- **FR-PRD-05 (P1)** Archived products are hidden from sale entry but keep their history.

### M4 Inventory
- **FR-INV-01 (P0)** Every stock change is a movement row: `purchase`, `sale`, `adjustment`,
  `return_in`, `return_out`, `transfer`, `opening`, `waste`. Immutable once written.
- **FR-INV-02 (P0)** Movement and balance update commit atomically; balance can never go negative
  unless the business setting `allow_negative_stock` is true (default false).
- **FR-INV-03 (P0)** Manual adjustment requires a reason note; it is audited.
- **FR-INV-04 (P0)** Stock ledger per product with running balance and filters by date/type.
- **FR-INV-05 (P0)** Low-stock list derived from balance vs. `reorder_level`.
- **FR-INV-06 (P1)** Reconciliation job compares derived balance from movements vs. cached
  `stock_levels`; mismatch raises a platform alert (never silently "fixes").
- **FR-INV-07 (P0)** Voiding a sale/purchase writes compensating movements; nothing is deleted.

### M5 Sales
- **FR-SAL-01 (P0)** Create a sale with 1..100 line items in one transaction; server computes all
  money from unit price + qty + discount + tax, ignoring client totals.
- **FR-SAL-02 (P0)** Per-business sequential invoice numbers, gap-free, allocated inside the
  transaction (no duplicates under concurrency).
- **FR-SAL-03 (P0)** Cost snapshot stored per line (`unit_cost_snapshot`) so historical margin is
  stable when costs change later.
- **FR-SAL-04 (P0)** Void a sale (owner/manager) with reason → compensating stock + status `voided`,
  excluded from revenue.
- **FR-SAL-05 (P0)** Idempotent creation via `Idempotency-Key` so a double-tap on a phone does not
  create two sales.
- **FR-SAL-06 (P1)** Optional customer attach, payment method (cash/card/upi/credit), amount paid,
  change due.
- **FR-SAL-07 (P1)** Daily sales list with totals, filters, CSV export.

### M6 Suppliers & purchases
- **FR-SUP-01 (P0)** CRUD suppliers (name, contact, phone, email, address, payment terms, notes).
- **FR-PUR-01 (P0)** Create purchase with lines (product, qty, unit cost, tax), status
  `draft → received → cancelled`.
- **FR-PUR-02 (P0)** Receiving a purchase writes `purchase` movements and updates moving-average
  cost in the same transaction.
- **FR-PUR-03 (P0)** Purchase number per business, gap-free.
- **FR-PUR-04 (P1)** Partial receive; unpaid amount tracked as payable (informational, no ledger).

### M7 Expenses
- **FR-EXP-01 (P0)** CRUD expenses: date, category, vendor, amount, payment method, note, receipt
  attachment.
- **FR-EXP-02 (P0)** Expense categories are per-business and seeded on business creation.
- **FR-EXP-03 (P1)** Recurring expense templates (rent, salary) that suggest entries.

### M8 Dashboard & analytics
- **FR-DASH-01 (P0)** KPI cards: revenue, gross profit, expenses, net, sales count, avg basket —
  for a chosen period with comparison to previous period.
- **FR-DASH-02 (P0)** Revenue trend, top products, category mix, low stock, recent activity.
- **FR-ANLY-01 (P0)** Product performance (units, revenue, margin, velocity, days of cover).
- **FR-ANLY-02 (P0)** Profit & loss summary by period.
- **FR-ANLY-03 (P1)** Sales heatmap by weekday/hour (when timestamps present).
- **FR-DASH-03 (P0)** All aggregates are SQL-side, indexed, cached in Redis with short TTL, and
  scoped by `business_id` by construction.

### M9 Demand forecasting
- **FR-AI-FC-01 (P0)** Generate 7- or 14-day demand per product for products with sufficient
  history; outputs point forecast + lower/upper band.
- **FR-AI-FC-02 (P0)** Return an explicit `insufficient_data` result with the reason and the
  minimum requirement — never a fabricated number.
- **FR-AI-FC-03 (P0)** Store every run with model version, params, metrics and feature window.
- **FR-AI-FC-04 (P1)** Suggested reorder quantity = forecast over lead time + safety stock − on hand.
- **FR-AI-FC-05 (P1)** Accuracy dashboard: WAPE/MASE per product and overall, backtested.

### M10 Anomaly detection
- **FR-AI-AN-01 (P0)** Detect daily-revenue anomalies, expense spikes, margin drops and negative
  stock events; produce severity + human-readable explanation + contributing numbers.
- **FR-AI-AN-02 (P0)** Alerts are dismissible/acknowledgeable, deduplicated per (entity, day, type).
- **FR-AI-AN-03 (P0)** Requires a warm-up window (14 days); before that the panel says
  "learning".
- **FR-AI-AN-04 (P1)** Sensitivity setting changes threshold multiplier, not the model.

### M11 Invoice upload & OCR
- **FR-OCR-01 (P0)** Upload PDF/JPG/PNG ≤ 10 MB; validate real content type by magic bytes; store in
  object storage under a per-business prefix.
- **FR-OCR-02 (P0)** Async extraction job returns supplier guess, invoice number/date, line items,
  totals, and a per-field confidence.
- **FR-OCR-03 (P0)** User reviews, corrects and confirms in a side-by-side UI; confirmation creates a
  **draft purchase**, not a posted one.
- **FR-OCR-04 (P0)** Mapping line items to catalogue products is assisted (barcode/SKU/name
  similarity) but always user-confirmed.
- **FR-OCR-05 (P0)** Failed extraction is a normal state with retry and manual-entry fallback.

### M12 AI business assistant
- **FR-AST-01 (P0)** Ask questions in natural language; answers must be grounded in tool results
  from the user's authorized business data.
- **FR-AST-02 (P0)** Every answer cites the numbers and the period it used; if tools return nothing,
  say so instead of guessing.
- **FR-AST-03 (P0)** Assistant cannot read across tenants and inherits the caller's role; staff get
  a reduced tool set (no cost/profit tools).
- **FR-AST-04 (P1)** Conversation history persisted per user+business, capped and purged after 30 days.
- **FR-AST-05 (P0)** If the LLM provider is unavailable, the endpoint returns 503 with a retry hint and
  the UI shows a plain error — the rest of the app is unaffected.

### M13 Notifications & audit
- **FR-NOT-01 (P0)** In-app notifications: low stock, anomaly alert, OCR job finished, invitation.
- **FR-NOT-02 (P1)** Email for the same events, respecting per-user preferences.
- **FR-AUD-01 (P0)** Audit every write that touches money, stock, membership or auth: actor, action,
  entity, before/after diff (redacted), IP, user agent, request id.
- **FR-AUD-02 (P0)** Owners can view and filter audit log; it is append-only and never exposed to staff.

### M14 Platform administration
- **FR-ADM-01 (P0)** List/search businesses, view health (users, products, sales volume, last
  activity), suspend/reactivate.
- **FR-ADM-02 (P0)** Platform metrics: signups, active tenants, jobs queue depth, AI error rate.
- **FR-ADM-03 (P0)** Support access: time-boxed, read-only, reason-required, fully audited.
- **FR-ADM-04 (P1)** Model registry view: versions, metrics, rollout state.

---

## 5. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-PERF-01 | p95 < 300 ms for list/detail endpoints at 10k products / 200k sales per tenant |
| NFR-PERF-02 | p95 < 800 ms for dashboard aggregates on 12 months of data (Redis-cached, 60 s TTL) |
| NFR-PERF-03 | Sale creation p95 < 400 ms including stock movement and audit write |
| NFR-SCALE-01 | 1,000 tenants, 100k products, 10M sale items without schema change; verified by seed benchmark |
| NFR-AVAIL-01 | AI/OCR/email outages never fail non-AI writes; degraded UI states are explicit |
| NFR-SEC-01 | No cross-tenant read or write is possible through the API (tested, doc 10 §4) |
| NFR-SEC-02 | Secrets only via environment; no secret in the repo, logs, or error responses |
| NFR-PRIV-01 | Passwords never logged or serialized; PII minimized in audit diffs |
| NFR-DATA-01 | Every money write is transactional and rollback-safe; no partial sale/purchase |
| NFR-DATA-02 | Nightly logical backup + tested restore procedure documented |
| NFR-UX-01 | Every page implements loading, empty, error, validation, permission-denied, and offline states |
| NFR-UX-02 | WCAG 2.1 AA contrast, 16px base type, keyboard-navigable, mobile ≥ 360 px |
| NFR-MAINT-01 | Layered backend (router → service → repository); no SQL in routers; no HTTP in services |
| NFR-OBS-01 | Structured JSON logs with `request_id`, `business_id`, `user_id`; `/health` and `/ready` |
| NFR-TEST-01 | ≥ 80% line coverage on services; 100% of permission matrix cases covered |

---

## 6. Success metrics

Product: 5 pilot shops, ≥ 3 using it weekly after 4 weeks; time-to-first-sale ≤ 10 minutes from
signup; ≥ 70% of invoices processed via OCR with ≤ 2 manual corrections per invoice.

AI (measured, not claimed): forecast WAPE ≤ 30% at 7 days on shops with ≥ 8 weeks of history and
≥ 3 sales/day; anomaly alerts precision ≥ 60% as judged by pilot owners (labelled feedback);
assistant answers correct-and-grounded ≥ 90% on a 50-question evaluation set.

---

## 7. Assumptions and dependencies

- MySQL 8.0+ (window functions, generated columns, CHECK constraints used in design).
- Redis 7 for cache, rate-limit counters, job queue.
- S3-compatible object storage (MinIO in dev) for receipts, invoice files, product images.
- An LLM provider behind an interface (`LLMClient`) with a deterministic local stub for dev/tests.
- OCR engine behind an interface (`OCREngine`): `tesseract`/`docTR` locally, cloud OCR optional.
- Users are on modern mobile/desktop browsers; shops often have poor connectivity → payloads stay
  small, no giant client bundles, no polling storms.

## 8. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Cold start: new shop has no history | AI looks useless on day 1 | Honest "learning" states; value from day 1 comes from inventory + sales + dashboard |
| OCR accuracy on poor photos | Wrong purchases | Draft + human confirm + confidence highlighting + manual fallback |
| Tenant leak bug | Existential for trust | Repository-level scoping + cross-tenant test matrix + review checklist |
| Scope: 14 modules × production quality | Never ships | 16-week ladder, each week ends with a working vertical slice |
| LLM cost/abuse | Runaway bill | Per-business daily quota, caching of common questions, tool-only grounding |
