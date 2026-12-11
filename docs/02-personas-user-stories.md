# 02 — Personas & User Stories with Acceptance Criteria

---

## 1. Personas

### P1 — Priya, the owner-operator ("I need to know if I'm making money")
37, runs a 900 sq ft grocery in a mid-size town. Two employees. Uses a notebook and a calculator.
Smartphone is her primary computer. Pain: she reorders stock by memory, discovers dead stock at
quarter end, and suspects shrinkage but cannot prove it. Success: an app she can open on the counter
tablet and in 20 seconds know today's takings, this month's profit and what to order.

### P2 — Ramesh, the manager ("Keep the shop running")
45, opens the shop, receives deliveries, handles upset customers. Trusted but not an owner. Needs to
record purchases and fix mistakes without being able to see profit margins or payroll-level numbers.
Fears nothing more than "the software deleted my sale".

### P3 — Sneha, the counter staff ("It must be faster than the notebook")
22, part-time, handles 150 transactions a day at peak. Types fast on a phone. If entering a sale
takes more than 20 seconds, she will go back to paper. Needs: search by barcode/SKU/name, add to cart,
total, done. No cost prices visible.

### P4 — Arjun, the multi-shop owner (platform stress case)
39, runs three shops under two businesses. Opens ShopSight in the morning, switches between shops.
Needs strict isolation, per-shop dashboards, and an audit trail when a manager edits something.

### P5 — Meera, the platform admin (ShopSight operator)
Backend engineer on support rotation. Needs to find a tenant, diagnose ("is it them or us?"), and
read their state *with consent and a reason*, without ever being able to edit their business records.

### P6 — The AI itself? No.
Deliberate design note: the assistant is a feature, never a persona. It never acts without a human
confirming the action (e.g. it can *propose* a reorder, the owner clicks it).

---

## 2. Story format

Each story: `id — As a <role>, I want <capability>, so that <outcome>`, followed by acceptance
criteria that a test can literally encode. AC uses Given/When/Then.

---

## 3. M1 Authentication

**US-AUTH-01** — As a visitor, I want to create an account with email and password so I can start
using ShopSight.
- AC1 Given a valid unused email and a 12-char password, When I submit registration, Then a user is
  created with an Argon2id hash and I receive access + refresh tokens and a `201`.
- AC2 Given an email already registered, Then `409 EMAIL_ALREADY_REGISTERED`, and the message is
  identical whether the account is active or deactivated (no enumeration).
- AC3 Given a password shorter than 10 chars, Then `422 VALIDATION_ERROR` naming the field.
- AC4 Given 6 failed logins on one email+IP within 15 minutes, Then `429 TOO_MANY_ATTEMPTS` with
  `Retry-After`.

**US-AUTH-02** — As a user, I want my session to survive a page reload but be revocable.
- AC1 Access token expires in 15 min; a `401 TOKEN_EXPIRED` from any call triggers exactly one
  refresh attempt, then a retry of the original request.
- AC2 Using a refresh token twice revokes the entire token family and forces re-login; the second use
  returns `401 REFRESH_REUSE_DETECTED`.
- AC3 Logout makes the refresh token unusable immediately (server-side, not just client deletion).

**US-AUTH-03** — As a user who forgot their password, I want a reset link that expires.
- AC1 Requesting a reset always returns `202` regardless of whether the email exists.
- AC2 The token is stored hashed, single-use, valid 30 minutes, and invalidated by any password change.

---

## 4. M2 Business & membership

**US-BIZ-01** — As a new user, I want to create my business and land on a usable dashboard.
- AC1 Creating a business creates, in one transaction: the business, an `owner` membership, default
  settings, seeded expense categories, and a welcome notification.
- AC2 If any step fails, nothing is persisted (verified by forcing a failure mid-transaction).
- AC3 The post-signup wizard collects shop name, currency, and optional first products in ≤ 3 steps;
  the user can skip products and still reach the dashboard.

**US-BIZ-02** — As an owner, I want to invite my manager with limited rights.
- AC1 Invitation email contains a single-use token valid 7 days; accepting it creates a membership
  with the invited role, and the inviter sees them listed as "active".
- AC2 An expired token returns `410 INVITATION_EXPIRED` with a "request a new invite" action.
- AC3 A user already in the business gets `409 ALREADY_A_MEMBER`, not a duplicate row.

**US-BIZ-03** — As an owner, I want to be unable to lock myself out of my own business.
- AC1 Demoting or deactivating the last active owner returns `409 LAST_OWNER_REQUIRED`.
- AC2 Concurrent attempts to demote both of two owners cannot both succeed (serialized inside the
  transaction; verified by a two-thread test).

**US-BIZ-04** — As a member of two businesses, I never see the wrong shop's data.
- AC1 The active business is always explicit in the URL/header; switching shops changes every query
  scope and clears cached server state for the previous shop.
- AC2 Requesting business B's resource while acting as a member of A returns `404 NOT_FOUND`
  (not `403`, to avoid existence leaks).

---

## 5. M3 Products & categories

**US-PRD-01** — As an owner, I want to add my top 20 products in a few minutes.
- AC1 Required: name, selling price, unit. SKU auto-generated if blank (`SKU-0001` style, per business).
- AC2 Duplicate SKU → `409 SKU_TAKEN` naming the SKU; duplicate barcode → `409 BARCODE_TAKEN`.
- AC3 After adding, products appear immediately in sale search without a page reload.
- AC4 Empty state offers "add product" and "import CSV", never a blank table.

**US-PRD-02** — As an owner, I want to archive a product without losing its sales history.
- AC1 Archiving sets `is_active=false` and `deleted_at`; it disappears from sale search and low-stock
  lists but its historical sale lines still render with the product name.
- AC2 Attempting to sell an archived product returns `409 PRODUCT_INACTIVE`, with a link to reactivate.

**US-PRD-03** — As an owner importing a CSV, I want to see what will fail before anything is written.
- AC1 Dry-run returns counts `{valid, invalid, duplicates}` plus per-row errors with line numbers.
- AC2 Commit writes only valid rows, in one transaction, and reports partial success explicitly.

**US-CAT-01** — As an owner, I want categories that reflect my shop, nested one level deep.
- AC1 Duplicate name under the same parent → `409 DUPLICATE_CATEGORY`.
- AC2 Deleting a category with products → `409 CATEGORY_NOT_EMPTY`; the UI offers "move products".

---

## 6. M4 Inventory

**US-INV-01** — As an owner, I want to trust that the stock number is real.
- AC1 Recording a sale of 3 units writes one `sale` movement of −3 and decrements `stock_levels` in
  the same transaction; if the movement insert fails, the sale does not exist.
- AC2 With `allow_negative_stock=false`, selling more than available returns `409 INSUFFICIENT_STOCK`
  with `{product_id, requested, available}` and nothing is written.
- AC3 Two simultaneous sales of the last unit: exactly one succeeds (row-level `SELECT … FOR UPDATE`
  on the balance row; verified by a concurrency test).

**US-INV-02** — As a manager, I want to correct a counting mistake with a reason.
- AC1 An adjustment requires a non-empty note ≥ 5 chars and a delta ≠ 0.
- AC2 The adjustment appears in the product ledger with actor, timestamp, reason and running balance.
- AC3 Adjustments are visible in the owner's audit feed.

**US-INV-03** — As an owner, I want to see what is about to run out.
- AC1 Low-stock list = products where `on_hand ≤ reorder_level` and `is_active`, sorted by severity,
  each row showing days-of-cover when sales velocity allows it.
- AC2 A product with no sales shows "no recent sales" instead of a fabricated cover estimate.

**US-INV-04** — As an owner, I want a voided sale to put stock back.
- AC1 Voiding sale S writes +N compensating movements per line, sets status `voided`, and excludes
  it from revenue; the original movements remain visible and unchanged.
- AC2 Voiding twice returns `409 SALE_ALREADY_VOIDED`.

---

## 7. M5 Sales

**US-SAL-01** — As Sneha on the counter, I want to record a 3-item sale in under 20 seconds.
- AC1 Search matches name/SKU/barcode, debounced 250 ms, keyboard-first (↑↓, Enter to add, F2 to pay).
- AC2 Totals are recomputed server-side; if the client sends a stale total, the response returns the
  authoritative one and the UI reconciles visibly.
- AC3 On success the cart clears, a toast shows the invoice number, and the sale is undoable for
  exactly one action ("Undo" → void with reason `mistake`).

**US-SAL-02** — As Sneha on a flaky connection, I want to not create duplicate sales.
- AC1 Each submit carries an `Idempotency-Key`; a retried request with the same key returns the
  original `201` body and does not create a second sale.
- AC2 A different payload with a reused key returns `409 IDEMPOTENCY_KEY_REUSED`.

**US-SAL-03** — As an owner, I want invoice numbers I can reconcile against my notebook.
- AC1 Invoice numbers are sequential per business with no gaps and no duplicates; 50 concurrent sale
  creations produce 50 distinct sequential numbers (verified by test).
- AC2 A rolled-back sale does not consume a number visible to the user (allocation is inside the
  transaction and the counter row is locked).

**US-SAL-04** — As an owner, I want correct profit, not guessed profit.
- AC1 Each sale line stores `unit_cost_snapshot` from the product's moving-average cost at sale time.
- AC2 Later cost changes or purchase receipts do not alter historical margin; verified by a
  before/after assertion in the test suite.

---

## 8. M6 Purchases

**US-PUR-01** — As Ramesh, I want to record a delivery from a supplier.
- AC1 Creating a purchase with status `received` writes `purchase` movements and updates the product's
  moving-average cost atomically.
- AC2 Line quantity must be > 0; unit cost ≥ 0; a purchase must have ≥ 1 line.
- AC3 Cancelling a `received` purchase writes reversing movements and is refused if the goods were
  already sold below the reversal amount (`409 CANNOT_REVERSE_PURCHASE`).

**US-PUR-02** — As an owner, I want to know what I owe suppliers.
- AC1 Supplier detail shows total purchases, total paid (from `paid_amount` per purchase), and outstanding.

---

## 9. M7 Expenses

**US-EXP-01** — As an owner, I want to log rent, power, salaries quickly.
- AC1 Creating an expense requires date, category, amount > 0; vendor and note optional.
- AC2 A receipt image can be attached; the same upload validation as invoices applies.
- AC3 Expense list supports month filter, category filter, and shows a monthly total.

**US-EXP-02** — As an owner, I want my profit number to reflect expenses.
- AC1 Dashboard net = gross profit − expenses for the same period, with the three components
  labelled on the card so the arithmetic is inspectable.

---

## 10. M8 Dashboard & analytics

**US-DASH-01** — As Priya opening the app at 9 am, I want a 20-second answer to "how is today going".
- AC1 Above the fold: today's revenue vs yesterday at the same hour, this month's revenue/profit,
  count of low-stock items, count of unread alerts.
- AC2 Every card states its period and comparison basis; none shows a number without a period.
- AC3 With zero data, cards show `0` plus "no sales yet" guidance — never a spinner forever or `NaN`.

**US-ANLY-01** — As an owner, I want to find dead stock.
- AC1 Product performance table is sortable by units sold in period, with "0 sales in 30 days" visible
  as a filter preset.
- AC2 Values tie exactly to the sales ledger for the same filters (verified by a test comparing
  aggregate endpoint vs. summing sales).

---

## 11. M9 Forecasting

**US-AI-FC-01** — As an owner, I want to know how much of each product to buy for next week.
- AC1 The panel lists products with forecast, confidence band, and suggested reorder quantity for
  products with ≥ 56 days of history and ≥ 20 sales in that window.
- AC2 Anything below the gate appears in a separate "not enough data yet" list showing what is missing
  ("needs 12 more days of sales").
- AC3 Every forecast row exposes "why": model version, history window, and top features — in plain
  language, not SHAP dumps.
- AC4 If the AI worker is down, the panel shows last successful run with its timestamp and a warning
  banner; the rest of the app is unaffected.

**US-AI-FC-02** — As an owner, I want to know if the forecasts are any good.
- AC1 An accuracy view shows WAPE and MASE per product and overall for the last 4 backtest windows,
  plus the naive baseline for comparison.
- AC2 A model that does not beat the baseline is labelled "not better than last week's average" rather
  than hidden.

---

## 12. M10 Anomalies

**US-AI-AN-01** — As an owner, I want to be told when something looks wrong, with a reason.
- AC1 Alert example: "Expenses on 3 Dec are 4.1× your 30-day median (₹18,400 vs ₹4,500); largest:
  'Equipment repair' ₹12,000."
- AC2 Each alert has severity (info/warn/critical), the metric, the observed vs expected value, the
  method, and a link to the underlying records.
- AC3 Acknowledging an alert hides it from the badge but keeps it in history; identical alerts are not
  re-raised for the same day/entity.
- AC4 Before 14 days of data, the panel says "learning — 6 of 14 days".

---

## 13. M11 Invoice OCR

**US-OCR-01** — As Ramesh, I want to photograph a supplier invoice and not retype it.
- AC1 Upload accepts PDF/JPG/PNG ≤ 10 MB; a renamed `.exe` is rejected by magic-byte sniffing with
  `415 UNSUPPORTED_FILE_TYPE`.
- AC2 Job states are visible: `queued → processing → needs_review → confirmed | failed`, with progress
  and an ETA-ish message; the page can be closed and revisited.
- AC3 Review screen shows the original document beside extracted fields; low-confidence fields are
  highlighted and cannot be confirmed without attention.
- AC4 Confirming creates a **draft** purchase; the user still chooses to post it.
- AC5 A failed extraction offers "retry" and "enter manually", and never shows invented line items.

**US-OCR-02** — As an owner, I want OCR to learn my suppliers.
- AC1 After confirming an invoice, the (supplier name → supplier id) mapping is stored and auto-applied
  next time with a "matched from history" hint.

---

## 14. M12 Assistant

**US-AST-01** — As Priya, I want to ask "which products made me the least money last month?"
- AC1 The assistant calls only whitelisted analytics tools scoped to her business and role, and the
  answer quotes the period and the numbers returned by those tools.
- AC2 If a tool returns no data, the answer says so; it does not estimate.
- AC3 Asked about another business or another tenant's data, it refuses and logs the attempt.
- AC4 Staff asking about profit receive a permissions explanation, not an empty answer.
- AC5 Each answer lists the tools/datasets used ("based on: product_performance, 1 Nov–30 Nov").

**US-AST-02** — As an owner, I want to act on advice without retyping.
- AC1 Suggested actions (e.g. "create purchase draft for 6 items") render as a button that opens a
  pre-filled draft for the user to confirm. The assistant never writes directly.

---

## 15. M13 Notifications & audit

**US-NOT-01** — As an owner, I want alerts where I already look.
- AC1 Bell badge shows unread count; the list marks read on open; email is optional per category.
- AC2 Notifications are per user, but their content is tenant-scoped; a user removed from a business
  stops receiving its notifications immediately.

**US-AUD-01** — As an owner investigating a discrepancy, I want to see who changed what.
- AC1 Filter by date, actor, entity type, action; each row expands to a before/after diff with
  password/token fields redacted.
- AC2 Audit rows are insert-only; no API path can update or delete them.

---

## 16. M14 Platform admin

**US-ADM-01** — As Meera, I want to diagnose a tenant without touching their data.
- AC1 Suspending a business makes all its members' requests return `403 BUSINESS_SUSPENDED` while
  keeping data intact and reversible.
- AC2 Support access requires a reason ≥ 20 chars, grants read-only for 60 minutes, and writes an
  audit row both on grant and on every read performed under it.
- AC3 Platform admin write endpoints on tenant business data do not exist — verified by an assertion
  that the route table contains none.

---

## 17. Cross-cutting stories

**US-X-01** — As any user, when something fails I get an actionable message, never a stack trace.
- AC1 Errors render with a human sentence, a stable machine `code`, and a `request_id` the support
  team can search.
- AC2 Network failure shows "You're offline — retry", keeps the form data, and does not double-submit.

**US-X-02** — As a staff user, I do not see what I am not allowed to see.
- AC1 Cost price, margin, profit and expense modules are hidden in the nav *and* the endpoints return
  `403 FORBIDDEN` when called directly.
- AC2 A permission denial in the UI is a designed page ("Ask your owner for access"), not a blank screen.
