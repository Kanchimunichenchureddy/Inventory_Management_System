# 11 — 16-Week Development Roadmap

One module at a time, each week ending with a **working vertical slice** (UI + API + DB + tests) and a
review stop. Nothing is "done" at the database layer only — that is how a project reaches week 12 with
no usable product.

Assumption: one focused developer (you) plus my implementation support, ~25–30 h/week. If you have
less, see §4 for the cut list.

---

## 1. Definition of done (every module)

A module is done only when all of these hold:

1. Migration applied, `alembic check` clean.
2. Models, schemas, repository, service, endpoints implemented per the API spec — no deviations.
3. Permission declared for every route and present in the matrix.
4. Unit + integration tests for the happy path and every listed error code.
5. Cross-tenant test covers the new routes automatically.
6. UI implements all seven page states.
7. Audit entries for the module's write actions.
8. Docs updated (endpoint table + a short "how it works" note).
9. Demo script runs end-to-end from the seed script.

---

## 2. The plan

### Week 0 — Design review (now)
**Deliverable:** this packet. **Exit:** you approve or amend `docs/README.md` decisions.

### Week 1 — Foundation
- Repo layout, `docker-compose.yml` (api, db, redis, minio, mailhog), backend `app/` skeleton per doc 04.
- `Settings`, structured logging, request-id middleware, exception hierarchy + error envelope, `/health`,
  `/ready`.
- SQLAlchemy base, naming conventions, `TenantMixin`, `UnitOfWork`, `TenantRepository` skeleton.
- Alembic init + initial migration generated from `db/schema.sql`, `alembic check` in CI.
- CI: lint, typecheck, unit, integration against a MySQL service.
- Frontend skeleton: Vite + TS + Tailwind tokens, router, `AppShell`, design-system primitives, API
  client with the error envelope and refresh single-flight.

**Exit:** `docker compose up` gives a working shell; a dummy endpoint returns the error envelope; CI is
green; the frontend renders a loading/empty/error/success page against it.

### Week 2 — Auth core
- Users, Argon2id, register/login/refresh/logout/me, token rotation + reuse detection, rate limits.
- Frontend: login, register, forgot/reset pages, auth context, `RequireAuth`, 401→refresh→retry.

**Exit:** E2E flow 12 (silent refresh) passes; reuse detection revokes the family; login rate limit
verified.

### Week 3 — Business & membership
- Businesses, settings, members, invitations, slug resolution, `TenantContext`, onboarding wizard.
- Permission matrix + the two security generators (isolation + permission) go live here — early, so
  every later module is covered by construction.

**Exit:** two tenants cannot see each other on any route that exists; owner/manager/staff differences
enforced server-side; onboarding creates a usable shop in one transaction.

### Week 4 — Categories & products
- CRUD, tree, per-tenant SKU/barcode uniqueness, archive semantics, CSV import with dry-run.
- Frontend: products table (filters, pagination, URL state), product form, empty states.

**Exit:** 20 products added in under 4 minutes by hand; import report is accurate; archived product
keeps its sale history.

### Week 5 — Inventory ledger
- `stock_levels` + `stock_movements`, opening stock on product create, adjustments, low stock, ledger
  view with running balance.
- Concurrency tests 1, 4 and the reconciliation job.

**Exit:** double-sale test passes; zero drift on the randomized fixture; low-stock list matches a
hand-computed expectation.

### Week 6 — Sales (the hot path)
- Sale creation with server-computed totals, invoice numbering, cost snapshot, void, idempotency,
  history list, CSV export.
- Frontend: counter UI (keyboard-first), cart, undo, sale detail, void dialog.

**Exit:** E2E flows 1, 4, 5, 6 pass; 50 concurrent sales → 50 unique numbers; property test on money
math green.

### Week 7 — Purchases & suppliers
- Suppliers CRUD, purchases (draft/receive/cancel), moving-average cost, reversal rules.
- Frontend: purchase form, receive action with "costs changed" feedback, supplier detail with
  outstanding.

**Exit:** avg-cost math verified with `Decimal` assertions; cancelling a purchase whose goods were sold
is refused.

### Week 8 — Expenses & dashboard
- Expense categories (seeded), expenses CRUD, receipt attachment via the upload pipeline.
- Dashboard summary, trend chart, KPI deltas, Redis cache with 60 s TTL, cache-hit logging.

**Exit:** dashboard numbers equal sums over raw rows for the same filters (assertion test); p95 under
800 ms on the 12-month bench fixture.

### Week 9 — Analytics
- Product performance, category mix, P&L, stock valuation, sales heatmap, export.
- Frontend: analytics page with Recharts, period selector in the URL.

**Exit:** "dead stock" preset returns the right products; margin excludes `staff`.

### Week 10 — Async infrastructure & hardening
- RQ queues, `job_runs`, retries/backoff, reconciler, scheduler container, notification fan-out,
  email via MailHog.
- Audit log module + owner UI.
- Buffer week: pay down debt, fix what weeks 1–9 exposed.

**Exit:** a job can fail, retry, dead-letter, and be retried from the admin API; audit feed shows the
last 30 days of actions with diffs.

### Week 11 — Demand forecasting
- `ml/forecasting`: data assembly, gates, features, LightGBM, baselines, backtest, intervals, metrics.
- Worker job, `forecast_runs`/`points`, API, accuracy endpoint, MLflow logging, registry rows.
- Frontend: forecast table, chart, "not enough data" list, accuracy badge, stale banner.

**Exit:** gate tests pass; baseline comparison shown honestly; a tenant with 6 months of seeded sales
gets a 7-day forecast whose WAPE is measured and recorded (not asserted to be good yet).

### Week 12 — Anomaly detection
- Robust z-score + IsolationForest, severity, explanation composer, dedupe upsert, warm-up state,
  acknowledgement, notifications.

**Exit:** seeded anomalies (injected expense spike, revenue drop) are detected with correct numbers in
the explanation; re-running produces no duplicates.

### Week 13 — Invoice OCR
- Upload + validation + storage, OCR engine interface, extraction with schema-constrained LLM, field
  confidence, reconciliation checks, review UI (side-by-side, low-confidence highlighting), confirm →
  draft purchase, supplier memory, retry.

**Exit:** E2E flow 7; 30 fixture invoices through the pipeline with measured field accuracy; an
unparseable file reaches `failed` with a manual fallback.

### Week 14 — Assistant
- Tool catalogue with per-role filtering, scoped execution, prompt with grounding contract, citations,
  post-check on numbers, conversation persistence, quota + cache, `503` degradation.
- Frontend: chat with citations and "based on" footer, permission-aware refused state.

**Exit:** golden set ≥ 90% grounded; cross-tenant and staff-profit probes refused 100%; provider down
leaves the rest of the app working (E2E).

### Week 15 — Platform admin, performance, security
- Admin console (tenants, metrics, jobs, models, support access with reason + expiry + audit).
- Performance pass against the bench fixture; `EXPLAIN` review of the top 15 queries; index additions
  if justified.
- Security pass: dependency audit, header check, upload fuzzing, IDOR sweep, secret scan.
- Observability: Prometheus metrics, dashboards, alerts on error rate and queue depth.

**Exit:** NFR latency targets met or explicitly reported with the gap; security checklist
(doc 09 §12) fully applied; no high-severity audit findings.

### Week 16 — Pilot, docs, deployment
- Deploy to a real host; run migration as a release step; backups + a tested restore.
- Onboard 3–5 pilot shops with the seed-free onboarding path; measure: time to first sale, weekly
  return, OCR zero-edit rate, forecast WAPE on real data, alert acknowledgement precision.
- Write the technical documentation set: architecture, runbooks (restore, rotate secrets, requeue jobs),
  API reference from OpenAPI, model cards, known limitations.
- Retro: what the metrics say, what to fix next.

**Exit:** a shop owner who has never seen the app records a sale without help; a restore from backup is
demonstrated; the docs are enough for another developer to run the system.

---

## 3. Review cadence

- **End of each week:** demo + a short note (what works, what is deferred, what changed in the design).
  I stop and wait for your go-ahead before the next module.
- **Design changes** discovered mid-module are proposed, not silently made. Anything that touches the
  schema or an API contract gets a one-paragraph proposal with the alternative.
- **Weekly 30-minute learning session** on the week's hardest concept (transactions and locking in
  week 5–6, feature engineering and leakage in week 11, prompting and grounding in week 14).

---

## 4. If you fall behind — cut in this order

Never cut: tenancy tests, auth, sales correctness, inventory ledger, audit.

1. Vision module (already last; drop entirely).
2. PDF/CSV exports and heatmap.
3. Partial purchase receiving; supplier outstanding balances.
4. Email notifications (keep in-app).
5. Assistant → keep the deterministic analytics screens, ship the chat later.
6. OCR → ship manual purchase entry, add OCR next cycle.
7. 14-day horizon → 7-day only.

---

## 5. What I need from you to start Week 1

1. **Approval** of `docs/README.md` decisions (or amendments).
2. Confirm target market details: default currency (INR assumed), timezone, and whether tax is
   inclusive or exclusive in prices — this changes sale-total math.
3. Whether you want the repo to stay in this folder and whether a git repo should be initialised here.
4. Optional accounts for week 13–14: an LLM API key and an S3-compatible bucket. Both have local stubs,
   so this is not blocking.
5. Confirmation that MySQL 8.0 is the deployment target (I validated on MySQL 9.5 locally because
   Docker is unavailable on this machine; CI should pin 8.0).
