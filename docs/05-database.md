# 05 — Database Design: ER Model, Schema, Invariants

Normative DDL: **[`db/schema.sql`](..//db/schema.sql)** — 37 tables, MySQL 8.0+.
This document explains *why* it looks like that, and what the application must guarantee on top of it.

---

## 1. ER diagram — commerce core

```mermaid
erDiagram
    users ||--o{ business_members : "joins"
    businesses ||--o{ business_members : "has"
    users ||--o{ refresh_tokens : "owns"
    users ||--o| businesses : "creates (owner)"
    businesses ||--|| business_settings : "has"
    businesses ||--o{ business_invitations : "issues"

    businesses ||--o{ categories : "owns"
    categories ||--o{ categories : "parent of"
    businesses ||--o{ products : "owns"
    categories ||--o{ products : "classifies"
    products ||--|| stock_levels : "balance"
    products ||--o{ stock_movements : "ledger"

    businesses ||--o{ customers : "owns"
    businesses ||--o{ suppliers : "owns"

    businesses ||--o{ sales : "records"
    sales ||--|{ sale_items : "contains"
    products ||--o{ sale_items : "sold as"
    customers ||--o{ sales : "buys"

    businesses ||--o{ purchases : "records"
    purchases ||--|{ purchase_items : "contains"
    products ||--o{ purchase_items : "bought as"
    suppliers ||--o{ purchases : "supplies"

    businesses ||--o{ expense_categories : "owns"
    expense_categories ||--o{ expenses : "classifies"
    businesses ||--o{ expenses : "records"

    businesses ||--o{ attachments : "stores"
    businesses ||--o{ document_sequences : "numbers"

    users {
      bigint id PK
      char26 public_id UK
      varchar email UK
      varchar password_hash
      varchar platform_role
      bool is_active
    }
    businesses {
      bigint id PK
      char26 public_id UK
      varchar slug UK
      char3 currency
      varchar timezone
      varchar status
      bigint owner_user_id FK
    }
    business_members {
      bigint id PK
      bigint business_id FK
      bigint user_id FK
      varchar role
      varchar status
    }
    products {
      bigint id PK
      bigint business_id FK
      varchar sku "UK per business"
      varchar barcode "UK per business"
      decimal selling_price
      decimal cost_price
      decimal reorder_level
      bool is_active
      datetime deleted_at
    }
    stock_levels {
      bigint product_id PK
      bigint business_id FK
      decimal on_hand
      decimal avg_cost
    }
    stock_movements {
      bigint id PK
      bigint business_id FK
      bigint product_id FK
      varchar movement_type
      decimal quantity_delta
      varchar reference_type
      bigint reference_id
    }
    sales {
      bigint id PK
      bigint business_id FK
      varchar invoice_no "UK per business"
      datetime sold_at
      decimal total
      varchar status
    }
    sale_items {
      bigint id PK
      bigint sale_id FK
      bigint product_id FK
      decimal quantity
      decimal unit_price
      decimal unit_cost_snapshot
      decimal line_total
    }
```

## 2. ER diagram — AI, documents and ops

```mermaid
erDiagram
    businesses ||--o{ invoice_documents : "uploads"
    attachments ||--o| invoice_documents : "file"
    invoice_documents ||--o{ invoice_line_items : "extracts"
    invoice_documents ||--o| purchases : "confirms into"
    suppliers ||--o{ invoice_documents : "matched to"
    products ||--o{ invoice_line_items : "matched by"

    model_versions ||--o{ forecast_runs : "produces"
    businesses ||--o{ forecast_runs : "requests"
    forecast_runs ||--|{ forecast_points : "contains"
    products ||--o{ forecast_points : "forecast for"

    businesses ||--o{ anomaly_alerts : "raises"
    users ||--o{ anomaly_alerts : "acknowledges"

    businesses ||--o{ assistant_conversations : "scopes"
    users ||--o{ assistant_conversations : "asks"
    assistant_conversations ||--|{ assistant_messages : "contains"

    attachments ||--o| cv_scans : "shelf image"
    cv_scans ||--o{ cv_detections : "detects"
    products ||--o{ cv_detections : "identified as"

    businesses ||--o{ notifications : "generates"
    users ||--o{ notifications : "receives"
    users ||--o{ notification_preferences : "configures"
    businesses ||--o{ audit_logs : "audits"
    users ||--o{ audit_logs : "acts"
    businesses ||--o{ support_access_grants : "consents to"
```

---

## 3. Table catalogue

### Identity & tenancy

| Table | Purpose | Uniqueness | Notes |
|---|---|---|---|
| `users` | Global identity, one row per person across all businesses | `email`, `public_id` | `platform_role` ∈ none/admin; email stored lowercased |
| `refresh_tokens` | Hashed, rotating, family-grouped sessions | `token_hash` | Reuse of a `used_at` token revokes the family |
| `password_reset_tokens` | Single-use reset | `token_hash` | 30 min, hashed, invalidated on password change |
| `businesses` | Tenant root | `slug`, `public_id` | `ON DELETE CASCADE` from members is *not* used: tenants are closed, not deleted |
| `business_settings` | 1-1 tenant config | PK = `business_id` | horizon ∈ {7,14}, sensitivity ∈ {low,medium,high} |
| `business_members` | User ↔ business M:N with role | `(business_id, user_id)` | The authorization source of truth |
| `business_invitations` | Pending invites | `token_hash` | Pending-uniqueness by `(business_id, email)` enforced in service (MySQL has no partial index) |

### Catalogue & inventory

| Table | Purpose | Uniqueness | Notes |
|---|---|---|---|
| `categories` | ≤ 3-level tree | `(business_id, parent_key, name)` | `parent_key` generated column solves MySQL's NULL-in-unique-index problem |
| `products` | Catalogue | `(business_id, sku)`, `(business_id, barcode)` | `deleted_at` soft delete; barcode nullable → multiple NULLs allowed, which is what we want |
| `stock_levels` | Cached balance + moving-average cost | PK `product_id` | Exactly one row per product; the row to `SELECT … FOR UPDATE` |
| `stock_movements` | Append-only ledger | none | `quantity_delta <> 0` CHECK; typed movements; `reference_type/id` points back at the sale, purchase, or adjustment |

### Trade

| Table | Purpose | Uniqueness | Notes |
|---|---|---|---|
| `customers` | Optional buyer records | none | soft delete |
| `suppliers` | Vendor records | none | soft delete |
| `sales` | Sale header | `(business_id, invoice_no)` | `status` completed/voided; void is not delete |
| `sale_items` | Sale lines | none | stores `product_name`, `sku_snapshot`, `unit_cost_snapshot` |
| `purchases` | Purchase header | `(business_id, purchase_no)` | `draft → received → cancelled` |
| `purchase_items` | Purchase lines | none | cost basis for moving average |
| `expense_categories` | Per-tenant taxonomy | `(business_id, name)` | seeded at business creation |
| `expenses` | Spend records | none | `amount > 0`; optional receipt attachment |

### Documents, AI, ops

| Table | Purpose | Uniqueness | Notes |
|---|---|---|---|
| `attachments` | File metadata | `object_key` | object key derived from tenant prefix + UUID |
| `invoice_documents` | OCR job + extraction result | none | status machine; `field_confidence` JSON per field |
| `invoice_line_items` | Extracted lines | `(invoice_document_id, line_no)` | `matched_product_id` + `match_method` for assisted mapping |
| `model_versions` | Registry of trained artifacts | `(model_name, version)` | metrics + gates JSON; status candidate/active/retired |
| `forecast_runs` | One row per (business, horizon, day) | `(business_id, horizon_days, run_date)` | the idempotency anchor for the forecast job |
| `forecast_points` | Daily per-product forecast | `(forecast_run_id, product_id, forecast_date)` | expected/lower/upper + reorder suggestion |
| `anomaly_alerts` | Detected anomalies | `(business_id, alert_type, entity_type, entity_key, alert_date)` | `entity_key` generated → dedupe works for NULL entity ids |
| `assistant_conversations` / `assistant_messages` | Chat history + tool trace | none | `expires_at` for 30-day purge |
| `cv_scans` / `cv_detections` | Shelf-image inference | none | detections carry box + confidence + human `reviewed` |
| `notifications` | Per-user in-app alerts | none | `read_at` for badge counting |
| `notification_preferences` | Per type opt-in | `(user_id, business_id, type)` | email vs in-app |
| `audit_logs` | Append-only activity log | none | before/after JSON, redacted; no UPDATE/DELETE path |
| `idempotency_keys` | Replay protection | `(business_id, user_id, idem_key)` | stores the original response for replay |
| `job_runs` | Durable job state | none | DB is the truth, Redis is transport |
| `document_sequences` | Gap-free numbering | `(business_id, doc_type)` | the row locked when allocating an invoice number |
| `support_access_grants` | Time-boxed admin read access | none | reason required, expires in 60 min, audited |

---

## 4. Tenancy model

**Chosen:** shared schema, shared tables, `business_id` discriminator on every tenant-owned table,
composite indexes leading with `business_id`.

| Approach | Cost per tenant | Isolation strength | Migration cost | Verdict |
|---|---|---|---|---|
| Shared schema + discriminator | ~0 | Application-enforced | One migration for all | **Chosen** |
| Schema per tenant | connection/pool overhead | Strong (DB-level) | N migrations, N backups | Rejected: 1,000 shops → 1,000 schemas |
| Database per tenant | highest | Strongest | worst | Rejected for v1 |

**The honest consequence:** MySQL has no row-level security, so isolation is a *code invariant*. That
is precisely why:

1. `TenantRepository` is the only class that builds SQL, and it takes a `TenantContext` at
   construction. There is no method on it that can run unscoped.
2. The platform-admin repository is a *different class* with an explicit `# noqa: tenant-scope` marker
   and its own test file — the exception is visible, not implicit.
3. `tests/security/test_tenant_isolation.py` parametrizes over the whole route table: for every
   business-scoped endpoint, user A of tenant B must receive 404/403. A new endpoint without a test
   fails the suite by construction of the route enumeration.

`business_id` is **never** accepted from a request body, query string, or model-generated tool
argument. It comes from the resolved path `slug` → `business_members` row.

---

## 5. Inventory invariants

### 5.1 The ledger is truth; the balance is a cache

`stock_movements` is append-only. `stock_levels.on_hand` is derived. They are written in the **same
transaction**, in this order: lock balance row → re-check availability → insert movement → update
balance. If any step fails, neither exists.

Reconciliation (nightly job) runs:

```sql
SELECT sl.product_id,
       sl.on_hand                               AS cached,
       COALESCE(l.derived, 0)                   AS derived,
       sl.on_hand - COALESCE(l.derived, 0)      AS drift
FROM stock_levels sl
LEFT JOIN (SELECT product_id, SUM(quantity_delta) AS derived
           FROM stock_movements
           WHERE business_id = :biz
           GROUP BY product_id) l ON l.product_id = sl.product_id
WHERE sl.business_id = :biz
  AND ABS(sl.on_hand - COALESCE(l.derived, 0)) > 0.0005;
```

Drift is **reported to platform admin, never auto-corrected**: a silent fix erases the evidence of the
bug that caused it. Zero drift is a test assertion in CI, on a randomized 2,000-movement fixture.

### 5.2 Running balance display

Computed, not stored, so backdated entries can't create a stale column:

```sql
SELECT id, created_at, movement_type, quantity_delta,
       SUM(quantity_delta) OVER (PARTITION BY product_id ORDER BY created_at, id) AS balance_after
FROM stock_movements
WHERE business_id = :biz AND product_id = :pid;
```

Verified to work on the target server (see §10).

### 5.3 Costing: moving weighted average

```
new_avg = (on_hand * avg_cost + qty_received * unit_cost) / (on_hand + qty_received)
```

Chosen over FIFO because: (a) shops reason in "average cost", (b) FIFO needs a layer table plus
consumption ordering, which is a large correctness surface for no decision value at this scale,
(c) FIFO retroactively changes historical COGS when an old invoice is entered late — owners read that
as a bug. FIFO stays a documented P2 upgrade path; `sale_items.unit_cost_snapshot` means switching
later does not rewrite history.

### 5.4 Negative stock

Controlled by `business_settings.allow_negative_stock` (default false). Checked in the service while
the balance row is locked, so two concurrent sales of the last unit cannot both pass.

---

## 6. Concurrency and transaction rules

| Rule | Reason |
|---|---|
| One transaction per service call (`UnitOfWork`), routers never commit | Partial sales must be impossible |
| Lock rows in ascending `product_id` order | Preventable deadlocks between two multi-line carts |
| `SELECT … FOR UPDATE` on `stock_levels` and on `document_sequences` | Correct serialization point |
| Invoice/purchase numbers allocated inside the transaction from `document_sequences` | Gap-free sequences under concurrency |
| `Idempotency-Key` inserted **first** in the transaction | Two simultaneous retries: one wins the unique key, the other replays |
| Job state transitions guarded by `UPDATE … WHERE status='queued'` and checking `rowcount` | Two workers cannot both claim a job |
| Aggregates computed in SQL, never by loading rows into Python | Correctness and memory |

**Isolation level:** MySQL default `REPEATABLE READ`. Row locks give us the serialization we need, and
`INSERT … ON DUPLICATE KEY UPDATE` handles the alert/job upserts. `SERIALIZABLE` is not used; it would
convert every read into a shared lock for no gain.

---

## 7. Money, time and numbers

- **Money:** `DECIMAL(14,2)` for totals, `DECIMAL(14,4)` for unit prices and costs (unit prices need
  sub-cent precision for pcs/kg goods), `DECIMAL(14,3)` for quantities. Python side uses `Decimal`
  end-to-end; Pydantic uses `condecimal`; JSON emits strings for money fields to avoid float parsing
  in JavaScript.
- **Rounding:** line total = `round(qty * unit_price − discount, 2, HALF_UP)`; header total = sum of
  line totals (never recomputed independently), so it always reconciles.
- **Time:** all `DATETIME(6)` in UTC. Business-local day boundaries (`businesses.timezone`) are applied
  in SQL with `CONVERT_TZ(...)` or in the service for aggregation windows. Display is client-side.
- **Sequence:** ULIDs for `public_id` (sortable, no enumeration). Only user-facing aggregates carry one.

---

## 8. Soft deletion policy

| Soft delete (`deleted_at`) | Never deleted | Hard delete allowed |
|---|---|---|
| `products`, `categories`, `customers`, `suppliers`, `expense_categories` | `sales`, `sale_items`, `purchases`, `purchase_items`, `stock_movements`, `expenses`, `audit_logs`, `forecast_*`, `anomaly_alerts` | `refresh_tokens`, `password_reset_tokens`, `idempotency_keys` (expired), `assistant_messages` (30-day purge) |

Principle: **master data is archived, transactional data is corrected by reversal, audit data is
permanent.** A voided sale is a business fact we must keep. A deleted product would orphan money.

---

## 9. SQLAlchemy & Alembic conventions

- SQLAlchemy 2.0 typed models: `Mapped[Decimal]`, `mapped_column(Numeric(14, 2))` — never `Float`.
- Naming convention on `MetaData` so Alembic generates stable constraint names:
  `ix_%(column_0_label)s`, `uq_%(table_name)s_%(column_0_N_name)s`, `ck_%(table_name)s_%(constraint_name)s`,
  `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s`, `pk_%(table_name)s`.
- Column order in models follows the DDL so `alembic revision --autogenerate` produces small diffs.
- `business_id` on every tenant model comes from a `TenantMixin` that also declares the index.
- Generated columns are declared as `Computed("IFNULL(parent_id, 0)", persisted=True)`.
- Migrations: one per module, named `NNNN_<module>_<change>`, each with a real `downgrade()`, and a
  data-migration note where relevant. `alembic upgrade head` runs as a release step, never on app boot.
- The initial migration is generated from this DDL and diffed against it in CI
  (`alembic check`) so the two can never silently diverge.

---

## 10. Verification record (actually executed, not assumed)

Run against **MySQL 9.5.0** on this machine (no Docker available). MySQL 9 is a superset of the 8.0
feature set used here (CHECK constraints 8.0.16+, generated columns 5.7+, window functions 8.0);
`utf8mb4_0900_ai_ci` is identical in both. Re-verify on MySQL 8.0 in CI before shipping.

| Check | Result |
|---|---|
| `db/schema.sql` applies to an empty database | **Pass** — 37 tables created, exit 0 |
| Duplicate root category `(1, 'Beverages')` | **Rejected** by `uq_categories_scope_name` (proves the generated `parent_key` works) |
| Same category name under a different parent | **Accepted** |
| `stock_movements.quantity_delta = 0` | **Rejected** by `ck_mov_nonzero` |
| `movement_type = 'theft'` | **Rejected** by `ck_mov_type` |
| `sale_items.quantity = 0` | **Rejected** by `ck_sale_items_qty` |
| Duplicate `(business_id, invoice_no)` | **Rejected** by `uq_sales_invoice` |
| Duplicate `(business_id, 7, run_date)` forecast run | **Rejected** by `uq_forecast_run` |
| `horizon_days = 10` | **Rejected** by `ck_fr_horizon` |
| Duplicate anomaly alert with `entity_id IS NULL` | **Rejected** by `uq_alert_dedupe`; `ON DUPLICATE KEY UPDATE` collapses to 1 row |
| Running balance via window function | **Correct**: 10 → 7 → 12 |
| Same SKU in two different businesses | **Accepted** (per-tenant uniqueness confirmed) |
| `ON DELETE SET NULL` on `categories.parent_id` | **Rejected by MySQL** (column backs a STORED generated column) → changed to `RESTRICT`, documented in the DDL |

Not yet verified (belongs to implementation): transaction rollback behaviour, lock contention under
concurrent sales, migration downgrade paths, index usage under load (`EXPLAIN` on 200k-row fixtures).
