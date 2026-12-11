# 10 — Testing Strategy

The purpose is confidence in *business workflows*, not in individual functions. A test that asserts a
repository returns a row tells us nothing about whether a manager can void a sale without corrupting
stock.

---

## 1. Pyramid

| Layer | Count (target) | Runtime budget | What it proves |
|---|---|---|---|
| Unit (services, ML, utils) | ~350 | < 60 s | Business rules in isolation, with fakes for repos |
| API integration (DB + app) | ~180 | < 5 min | Real MySQL, real transactions, real permissions |
| Frontend component (Vitest + RTL + MSW) | ~120 | < 90 s | Every page state; forms; permission gating |
| E2E (Playwright) | 12 flows | < 8 min | The user's actual journey across the stack |
| Security matrix (parametrized) | 2 generators | < 2 min | No cross-tenant and no role escalation anywhere |
| Model evaluation (pytest) | ~25 | < 3 min | Metrics beat baselines on fixtures; gates hold |

CI runs all of it on every PR. Anything slower than 15 minutes total gets split, not dropped.

---

## 2. Backend

### 2.1 Unit tests (services)

Fakes for repositories (`InMemoryProductRepo`, …) implementing the same protocol as the real ones.
What is tested here: business rules, validation boundaries, permission-independent logic.

```python
def test_sale_voiding_writes_compensating_movements(sale_factory, inventory_service, fake_repos):
    sale = sale_factory(items=[("milk", 3)])
    inventory_service.apply_sale(...)          # -3
    result = sales_service.void(sale, reason="customer changed mind", actor=owner)
    assert result.status == "voided"
    assert fake_repos.movements.last().quantity_delta == Decimal("3")
    assert result.total == Decimal("0.00")     # excluded from revenue
```

### 2.2 Integration tests (real MySQL)

- **Testcontainers-less fallback:** since CI may lack Docker, tests connect to a MySQL service and each
  test runs in a transaction that is rolled back. Where a test must test commit behaviour (migrations,
  sequences under concurrency), it creates and drops a dedicated schema.
- `factory-boy`-style factories for every aggregate: `BusinessFactory`, `ProductFactory`,
  `SaleFactory` (with items and movements), `InvoiceDocumentFactory`.
- Assertions are on API responses and on database state, not on mocks.

Coverage of the required scenarios:

| Area | Tests |
|---|---|
| Auth | register/login/refresh/rotate/reuse-detection/logout/reset; expired token; disabled account; lockout |
| Tenancy | every endpoint × foreign tenant (see §4) |
| Products | CRUD, duplicate SKU/barcode per tenant, archive keeps history, import dry-run vs commit |
| Inventory | movement + balance atomicity, insufficient stock, negative-stock setting, adjustment requires reason, reconciliation zero-drift |
| Sales | totals computed server-side, invoice sequence under 50 concurrent creations, idempotent replay, void reverses and excludes revenue, cost snapshot stability |
| Purchases | receive updates avg cost correctly (numeric assertion with `Decimal`), cancel reverses, refuse reversal when goods already sold |
| Expenses | validation, monthly totals tie to list |
| Dashboard | aggregate endpoint == sum over raw rows for the same filter (property-style assertion) |
| OCR | upload rejected by magic bytes, job state machine, confirm creates draft not posted, low-confidence guard |
| AI | insufficient-data contract, stale-run serving, provider-down → 503 + rest of app unaffected |
| Audit | every listed action produces exactly one row with correct actor and diff |
| Errors | every code in the catalogue has at least one test producing it |

### 2.3 Transaction and concurrency tests

These are the tests that justify the design; each spawns real threads against the real database:

1. **Double-sale of the last unit** — 2 threads, 1 unit available → exactly one 201, one
   `409 INSUFFICIENT_STOCK`, final `on_hand = 0`, exactly one movement.
2. **Invoice number uniqueness** — 50 concurrent sale creations → 50 distinct sequential numbers, no
   gaps.
3. **Idempotent retry race** — same key, 2 threads → one creation, both callers get the same body.
4. **Rollback integrity** — force a failure on the last line of a 3-line sale → no sale, no movements,
   no balance change, no consumed invoice number visible to the user.
5. **Last-owner demotion race** — 2 concurrent demotions of two owners → one succeeds, one
   `LAST_OWNER_REQUIRED`.
6. **Job claim race** — 2 workers on the same job row → one processes, one no-ops.

### 2.4 Property-based tests (hypothesis) for money math

`subtotal + tax − discount == total` and `total == Σ line_total` for randomly generated carts
(quantities with 3 dp, discounts, tax rates 0–28). This is where rounding bugs live, and examples are
shrunk to a minimal failing case.

---

## 3. Frontend

### 3.1 Component tests (Vitest + Testing Library + MSW)

Every page has a test file asserting **all seven states** (loading, empty, success, error, validation,
permission-denied, offline). That is a mechanical checklist, and it is how "we forgot the empty state"
stops being a review comment.

```tsx
it('shows guidance, not a blank table, when there are no products', async () => {
  server.use(http.get('/api/v1/businesses/shop/products', () => HttpResponse.json(emptyPage)));
  render(<ProductsPage />, { wrapper: providers });
  expect(await screen.findByText(/no products yet/i)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /add product/i })).toBeInTheDocument();
});
```

Also tested: form validation messages map onto fields; server 422 `details[].field` focuses the right
input; a 403 renders the permission page; money is never rendered as `NaN` or with float artefacts;
the cart disables submit while a sale mutation is in flight (double-submit prevention).

### 3.2 Accessibility checks

`jest-axe` on every page test (`expect(await axe(container)).toHaveNoViolations()`), plus keyboard-only
tests for the two highest-traffic flows (new sale, add product).

---

## 4. Security test matrix (the highest-value tests in the suite)

Two generators, run in CI:

**A. Tenant isolation.** Enumerate the app's route table; for every route containing `{slug}`, create
two tenants with a member in each and assert that tenant A's user gets `404` (not `403`, not `200`) for
every one of B's resource ids. New endpoint without a fixture → test fails loudly, which is the point.

**B. Permission matrix.** For every (route, method, role) triple, assert allowed/denied per doc 09 §2.
A role gaining access it shouldn't have fails the build. This is what makes the UI's hiding of nav
items a convenience rather than a security control.

Plus targeted tests: JWT tampering (signature, alg=none, expired, wrong `biz` claim), refresh reuse,
tenant id smuggled in a body/query (must be ignored, not honoured), IDOR on every `public_id` route,
mass-assignment attempts (`role: "owner"` in a profile PATCH → 422 because `extra='forbid'`).

---

## 5. End-to-end (Playwright)

Twelve flows, run against the full docker-compose stack with a seeded database:

1. Register → create business → add 3 products → record a sale → dashboard shows revenue.
2. Manager invite → accept → manager records purchase → stock rises → owner sees updated cost.
3. Staff login → cannot see Expenses in nav → direct URL → permission page → API returns 403.
4. Sale → void with reason → stock restored → revenue excludes it → audit row exists.
5. Insufficient stock → error is inline on the offending line → quantity corrected → sale succeeds.
6. Flaky network: intercept the sale POST, fail once, retry → exactly one sale created (idempotency in
   the real UI).
7. Invoice upload (PDF fixture) → queued → needs_review → correct a low-confidence field → confirm →
   draft purchase → receive → stock rises.
8. Forecast page with insufficient history → "needs N more days", no fabricated numbers.
9. Forecast page with a completed run → table renders with model version and accuracy badge.
10. Assistant question → answer contains a number that matches the analytics screen for the same period.
11. Two businesses, switch between them → each dashboard shows only its own data; no flash of the
    previous tenant's numbers.
12. Expired token during a session → refresh transparently → user continues without noticing.

Flow 12 is the one most likely to be silently broken by a client change, which is exactly why it is an
E2E test and not a unit test.

---

## 6. AI/ML evaluation tests

| Test | Assertion |
|---|---|
| Gate tests | 55 days of history → `insufficient_days` with `need: 56`; the API never returns a number |
| Baseline parity | On a fixture where seasonal naive is optimal (perfect weekly cycle), model WAPE within 5% of baseline |
| Metric correctness | WAPE/MASE/bias computed against hand-calculated values on a 10-row fixture |
| Leakage guard | Shuffling the future (`as_of`) cannot change training inputs — asserted by hashing the feature frame at two `as_of` values |
| Stockout masking | A day with `on_hand = 0` is excluded from the training target (asserted on the built frame) |
| Explanation | Anomaly explanation contains the actual observed and expected values from the fixture |
| OCR | Fixture invoices → field accuracy ≥ threshold; invented line items cannot be inserted (schema + text-presence check) |
| Assistant | Golden-set questions answered with numbers present in tool output; cross-tenant probe refused; staff profit probe refused |
| Degradation | LLM stub returns 500 → `/ai/assistant/messages` returns 503 and `/sales` still works |

Model metrics are asserted in CI on a **fixed synthetic dataset with a fixed seed**, so a prompt or
feature change that silently degrades quality fails the build rather than shipping.

---

## 7. Failure injection

Chaos-lite, run in the nightly job (not PRs):
- Kill the AI worker mid-run → run stays `failed`, previous forecast keeps serving, UI shows stale.
- Redis unavailable → API still serves reads (cache miss), enqueue fails loudly, business writes
  succeed; `/ready` reports 503.
- MySQL connection drop mid-transaction → clean rollback, `503` with retry hint, no partial sale.
- Object storage 500 during upload → clear error, no orphan DB row.
- SMTP down → invitation created, email job retried then dead-lettered, UI offers "copy invite link".

---

## 8. Data fixtures and seeding

- `scripts/seed_dev.py` — a realistic shop: 120 products across 8 categories, 6 months of sales with
  weekday seasonality, one promotion week, one stockout week, 40 purchases, 60 expenses, 2 suppliers
  with different lead times. Deterministic seed so screenshots and tests are comparable.
- `scripts/seed_bench.py` — load fixture for NFR checks: 1,000 products, 200k sales, 600k sale_items,
  12 months. Used for `EXPLAIN` review and p95 measurement, not for functional tests.

---

## 9. CI pipeline

```yaml
stages:
  - lint:        ruff, mypy --strict (app), eslint, tsc --noEmit
  - unit:        pytest -m "not integration and not slow"
  - integration: pytest -m integration           # MySQL service container
  - frontend:    vitest run --coverage
  - contract:    alembic check  +  openapi-typescript diff must be empty
  - security:    pip-audit, npm audit, bandit (high), gitleaks
  - e2e:         docker compose up -d && playwright test
  - nightly:     model evaluation + failure injection + bench
```

Merge gate: lint, unit, integration, frontend, contract, security green; E2E green for `main`.
Coverage targets are floors, not goals: services ≥ 80% line, repositories ≥ 70%, `ml/` ≥ 75% on the
evaluation module.

---

## 10. What is deliberately not tested, and why

- **Every UI pixel / visual regression** — the design system is small and stable; snapshot tests on
  charts would fail on every data point change and teach the team to rubber-stamp diffs.
- **Third-party LLM output quality per prompt** — we test our contract (schema, grounding, refusal),
  not model behaviour; provider changes are caught by the nightly golden set.
- **Load testing beyond the NFR benchmark** — 1,000 tenants is the stated target; simulating 10,000 is
  speculative work before there is a paying tenant at 100.
