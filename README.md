# Grocery Management System with AI (ShopSight AI)

A full-stack grocery store management platform with AI retail intelligence. It helps small shop owners
run daily operations (catalog, stock, POS sales, purchases, expenses) and answer the questions that
decide whether the month is profitable: what is selling, what is dead stock, what will run out, and
where the money went.

**Status: implemented and runnable** (backend FastAPI + frontend React/Vite). Backend auto-creates its
database schema on first run; migrations are not required for local development.

---

## 1. Problem statement

A small shop (grocery, pharmacy, hardware, boutique, café) usually runs on a paper notebook, a
spreadsheet, or WhatsApp orders. The owner knows the business by feel but cannot answer, on a Tuesday
morning, the four questions that decide profitability:

1. **What is actually selling, and what is dead stock sitting on the shelf?**
2. **What will run out next week, and how much should be ordered?**
3. **Where did the money go — margin leakage, odd expenses, discounts not sanctioned?**
4. **Is the number in the notebook even right?**

ShopSight AI is a multi-tenant web application that answers those questions from the shop's own
transaction data, and adds AI assistance only where it is grounded in that data.

### Non-goals (v1)

- Not an accounting package: no double-entry ledger, no tax filing, no bank reconciliation.
- Not an e-commerce storefront: no customer-facing checkout.
- Not multi-currency: one currency per business, fixed at creation.
- Not payroll, CRM pipelines, or manufacturing/BOM.
- Not offline-first: the app requires connectivity; it is responsive, not a PWA with sync.

---

## 2. Actors and roles

| Actor | Description | Default access |
|---|---|---|
| **Visitor** | Unauthenticated | Register, log in, reset password |
| **Business Owner** | Created the business (or was promoted) | Everything inside the business, including members, settings, audit log, platform-facing admin |
| **Manager** | Trusted employee | Catalogue, sales, purchases, expenses, invoices, analytics, AI; cannot manage members/settings/delete |
| **Sales Staff** | Counter | Record sales, view products and stock (no cost/price, no expenses, no profit) |
| **Inventory Staff** | Warehouse | Stock levels, adjustments, purchases receive, suppliers (no expenses/profit) |
| **Platform Admin** | ShopSight operator (email listed in `ADMIN_EMAILS`) | Tenant list, health, job queue, model registry, time-boxed read-only support access |

A user may belong to several businesses. The active business is always explicit (selected in the UI
and carried in requests), never "the user's only business".

The server-side permission matrix lives in `backend/app/core/permissions.py` and is enforced on every
route via `require_permission(...)`.

---

## 3. Tech stack

### Backend
- **FastAPI** (Python 3.10+) — REST API under `/api/v1` (auth router is mounted at `/auth`).
- **SQLAlchemy 2.0** (synchronous ORM) with **PyMySQL** for MySQL 8.0, or a **SQLite** fallback when
  no database host is configured (auto-creates `grocery_ai.db`).
- **Pydantic v2** for request/response validation.
- **Argon2id** password hashing (`argon2-cffi`).
- **PyJWT** (HS256) access tokens, 15 min TTL; opaque refresh tokens (SHA-256 hashed, 7 days,
  rotated on use, reuse-detection revokes the whole family).
- **python-dotenv** for configuration; `ADMIN_EMAILS` grants platform admin on registration.
- **Google Gemini** (`gemini-2.5-flash`) for the grounded AI assistant and invoice OCR structuring,
  with a deterministic offline fallback (`ASSISTANT_PROVIDER_DOWN` / no API key).

### Frontend
- **React 18** + **Vite** (JSX, not TypeScript).
- **React Router** is available; the app uses hash-based routing in `App.jsx`.
- **TanStack React Query** for server state, **Zod** for client-side schemas.
- **Tailwind CSS** for styling, light/dark theme via `data-theme`.
- Plain `fetch` through `frontend/src/api/*` (cookie credentials included).

### Tooling
- `make setup` / `make dev-api` / `make dev-web` / `make test` / `make build-web`.
- `scripts/backup_restore.py` for verified SQLite hot backup/restore.
- Optional **Redis** for shared dashboard caching (empty `REDIS_URL` disables it).

---

## 4. System design

### 4.1 Topology

```
Browser (React SPA)
   │ HTTPS /api/v1  (cookies for auth)
   ▼
FastAPI (uvicorn)  ──SQL──►  MySQL 8.0  (or SQLite fallback)
   │
   └── Gemini API (assistant + OCR)  [optional, degrades gracefully]
```

A single codebase, one process for local dev. Heavy ML imports are intentionally avoided in the API
process.

### 4.2 Request lifecycle

```
HTTP → middleware (request id, security headers, metrics)
     → router (path/query/body validation)
     → dependency: get_db (SQLAlchemy session)
     → dependency: get_current_user (JWT/cookie → User)
     → dependency: TenantContext + require_permission (business + role)
     → service/route handler (business rules, transaction)
     → SQLAlchemy models → database
     ← Pydantic response
```

- `TenantContext` carries `business_id`, `user`, `role`; it is the only source of `business_id`.
- Business data is scoped by `business_id` on every query (multi-tenant discriminator).
- Auth tokens are stored in **HttpOnly cookies** (`access_token`, `refresh_token`); the frontend never
  touches them via JavaScript.

### 4.3 Transaction and concurrency

- One SQLAlchemy session per request; handlers `commit()` on success.
- Stock changes go through `apply_stock_movement` (in `routers/inventory.py`), which updates
  `StockLevel` and writes an `InventoryMovement` in the same transaction.
- Invoice/purchase numbers are allocated per business inside the transaction.
- Idempotency keys protect sale/purchase/expense creation from double-submit.

### 4.4 Inventory model

- `StockLevel` holds the cached `quantity_on_hand` per product.
- `InventoryMovement` is an append-only ledger (`movement_type`: `opening_stock`, `purchase`,
  `sale`, `adjustment`, `return`, `waste`, …) with `quantity_delta` and a running `balance_after`.
- Negative stock is blocked unless the business setting allows it.
- Reconciliation compares the cached level against the sum of movements.

### 4.5 Caching

- In-memory/Redis dashboard cache with a short TTL (60 s) when `REDIS_URL` is set.
- Cache misses always recompute from the database; cache is never the source of truth.

### 4.6 File storage

- Uploads (invoices, receipts, product images) are validated by size and magic bytes, then stored
  under a per-business prefix. Local dev stores them on disk; production can point at S3-compatible
  storage.

---

## 5. User flows

### 5.1 First run: visitor → shop with products

1. Register (`/auth/register`) with email + password → user created, HttpOnly auth cookies set.
   A new business is created in the same transaction with an `owner` membership.
2. Log in (`/auth/login`) → rate-limited (5 failures / 60 s).
3. Open the app → if zero businesses, route to onboarding (create business).
4. Add products (manual or CSV import with dry-run) → stock ledger gets an `opening_stock` movement.
5. Record the first sale → stock decrements, dashboard shows revenue.

### 5.2 Daily sale (hot path)

1. Counter opens "New Sale", searches products by name/SKU/barcode.
2. Adds lines with quantities; client shows a preview total (display only).
3. Submit `POST /sales` with an `Idempotency-Key`.
4. Server validates stock, computes totals server-side, allocates an invoice number, writes the sale
   + sale items + stock movements + audit entry in one transaction.
5. On success: cart clears, toast shows invoice number, 10-second "Undo" (voids with reason
   `mistake`).
6. Insufficient stock → `409 INSUFFICIENT_STOCK` with the offending line highlighted; nothing written.

### 5.3 Purchase receiving

1. Create a purchase (draft or received) with supplier, lines (qty, unit cost).
2. Receiving writes `purchase` movements and updates the product's moving-average cost.
3. Cancel a received purchase writes reversing movements; refused if goods were already sold below
   the reversal amount.

### 5.4 Invoice OCR

1. Upload PDF/JPG/PNG (≤ 10 MB) → validated by magic bytes → stored under business prefix.
2. Async extraction (Gemini) returns supplier guess, invoice no/date, line items, per-field
   confidence.
3. Review screen: original document beside extracted fields; low-confidence fields highlighted.
4. Confirm → creates a **draft** purchase (never auto-posts). Supplier mapping is remembered.

### 5.5 AI assistant

1. Ask a question in natural language.
2. Assistant calls only whitelisted, role-filtered, read-only analytics tools scoped to the business.
3. Answer quotes the period and numbers; citations list the tools used.
4. If the LLM is unavailable → `503 AI_UNAVAILABLE`; the rest of the app keeps working.

### 5.6 Session refresh

1. Access token expires in 15 min → `401 TOKEN_EXPIRED` triggers a single refresh attempt, then a
   retry of the original request.
2. Reusing an already-used refresh token revokes the whole family (`REFRESH_REUSE_DETECTED`).
3. Logout revokes the refresh family server-side and clears cookies.

---

## 6. Modules

Every feature maps 1-to-1 across backend and frontend:

| Module | Backend | Frontend | Purpose |
|---|---|---|---|
| `auth` | `routers/auth.py`, `models/user.py` | `components/auth/` | Register, login, refresh, logout, forgot/reset password, `/me` |
| `businesses` | `routers/businesses.py`, `models/business.py` | `components/businesses/` | Multi-tenant workspaces, members, invitations, settings, slug resolution |
| `categories` | `routers/categories.py`, `models/category.py` | `components/categories/` | Hierarchical category tree |
| `products` | `routers/products.py`, `models/product.py` | `components/products/` | Catalogue, SKU/barcode uniqueness, archive, CSV import |
| `inventory` | `routers/inventory.py`, `models/inventory.py` | `components/inventory/` | Stock levels + append-only movement ledger, adjustments, low stock |
| `sales` | `routers/sales.py`, `models/sale.py` | `components/sales/` | POS counter, cart, totals, invoice numbers, void, idempotency, export |
| `suppliers` | `routers/suppliers.py`, `models/supplier.py` | `components/suppliers/` | Vendor CRUD |
| `purchases` | `routers/purchases.py`, `models/purchase.py` | `components/purchases/` | Draft/receive/cancel, moving-average cost, reversal guards |
| `expenses` | `routers/expenses.py`, `models/expense.py` | `components/expenses/` | Expense CRUD, categories, receipts |
| `dashboard` | `routers/dashboard.py` | `components/dashboard/` | KPI cards, trends, period deltas |
| `analytics` | `routers/analytics.py` | `components/analytics/` | Product/category performance, P&L, stock valuation, heatmap |
| `forecasts` | `routers/forecasts.py`, `models/forecast.py` | `components/forecasts/` | 7/14-day demand forecast, accuracy, reorder suggestions |
| `anomalies` | `routers/anomalies.py`, `models/anomaly.py` | `components/anomalies/` | Robust z-score anomaly alerts, acknowledgement |
| `invoices` | `routers/invoices.py`, `models/invoice.py` | `components/invoices/` | Upload, OCR extraction, review, confirm → draft purchase |
| `jobs` | `routers/jobs.py`, `models/job.py` | `components/jobs/` | Background job status, retry |
| `audit` | `routers/audit.py`, `models/audit.py` | `components/audit/` | Append-only audit feed with diffs |
| `ai_insights` | `routers/ai_insights.py`, `models/ai_insight.py` | `components/ai_insights/` | Grounded Gemini assistant |
| `admin` | `routers/admin.py`, `models/admin.py` | `components/admin/` | Platform admin console |

---

## 7. API overview

- Base path: `/api/v1` (auth endpoints are mounted at `/auth`).
- Auth: `Authorization: Bearer <access_token>` (15 min) or HttpOnly cookies; refresh rotates tokens.
- Tenant scoping: `/businesses/{slug}/...`; a non-member receives `404`.
- Pagination: `?page&page_size` (max 100) → `{items, page, page_size, total, total_pages}`.
- Money fields are strings (`"1250.00"`) to avoid float parsing in JavaScript.
- Idempotency: `Idempotency-Key` required on `POST /sales`, `/purchases`, `/expenses`, `/invoices`.
- Errors use a single envelope: `{error: {code, message, details, request_id}}`.
- Health: `GET /health` (liveness), `GET /ready` (DB ping). Metrics: `GET /metrics`.
- Interactive docs: `http://localhost:8000/docs` (Swagger) and `/redoc`.

---

## 8. Database

- Default: **SQLite** file `backend/grocery_ai.db` (auto-created, WAL mode, foreign keys on).
- Optional: **MySQL 8.0** via `DATABASE_URL=mysql+pymysql://...` (or `DB_HOST`/`DB_NAME` env vars).
- Schema is created on startup via `Base.metadata.create_all` (no migration step needed for dev).
- Core tables: `users`, `businesses`, `business_members`, `categories`, `products`, `stock_levels`,
  `inventory_movements`, `sales`, `sale_items`, `suppliers`, `purchases`, `purchase_items`,
  `expenses`, `expense_categories`, `audit_logs`, `refresh_tokens`, `password_reset_tokens`,
  `business_invitations`, `invoices`/`invoice_line_items`, `forecast_runs`/`forecast_points`,
  `anomaly_alerts`, `jobs`, `notifications`, `attachments`.

---

## 9. Getting started

### Prerequisites
- Python 3.10+
- Node.js 18+ and npm

### Setup
```bash
# Install backend + frontend dependencies
make setup

# Configure environment
cp .env.example backend/.env
# Edit backend/.env: set SECRET_KEY (openssl rand -hex 32), ADMIN_EMAILS, etc.
# Optional: frontend/.env with VITE_API_URL=
```

### Run
```bash
# Terminal 1 — backend API on http://localhost:8000
make dev-api
# (or: cd backend && .venv/bin/uvicorn main:app --reload --port 8000)

# Terminal 2 — frontend SPA on http://localhost:5173
make dev-web
# (or: cd frontend && npm run dev)
```

### Test
```bash
make test                 # backend pytest suite
cd frontend && npm test   # frontend vitest suite
cd frontend && npm run typecheck
```

### Build frontend
```bash
make build-web
```

### Backup / restore (SQLite)
```bash
make backup   # BACKUP_OUT=backups/grocery.db
make restore  # BACKUP_IN=backups/grocery.db
```

---

## 10. Configuration (backend/.env)

| Variable | Description |
|---|---|
| `DATABASE_URL` | Full DB URL (MySQL or SQLite). If unset, built from `DB_HOST`/`DB_NAME` (MySQL) or falls back to SQLite |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | MySQL connection parts |
| `SECRET_KEY` | JWT signing secret (use `openssl rand -hex 32`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token TTL (default 15) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Refresh token TTL (default 7) |
| `COOKIE_SECURE` | Set `true` behind HTTPS |
| `ADMIN_EMAILS` | Comma-separated emails granted platform admin on registration |
| `GEMINI_API_KEY` | Google Gemini key for assistant + OCR |
| `GEMINI_MODEL` | Model name (default `gemini-2.5-flash`) |
| `GEMINI_TIMEOUT_SECONDS` | LLM timeout (default 20) |
| `ASSISTANT_DAILY_QUOTA` | Per-business daily assistant quota (default 50) |
| `ASSISTANT_PROVIDER_DOWN` | Force AI degradation for testing (`true`/`false`) |
| `REDIS_URL` | Optional Redis URL for shared caching |
| `VITE_API_URL` | Frontend API base (empty in dev → Vite proxy) |

Frontend env goes in `frontend/.env`.

---

## 11. Security highlights

- Passwords hashed with Argon2id; login rate-limited (5 attempts / 60 s).
- Auth cookies are HttpOnly, `SameSite=Lax`, Secure when `COOKIE_SECURE=true`.
- Refresh-token rotation with reuse detection (revokes the whole family on replay).
- Multi-tenant isolation: every query scoped by `business_id` from `TenantContext`; non-members get
  `404` (no existence leak).
- Role-based permissions enforced server-side on every route; UI hiding is a convenience only.
- Cost/price/margin fields stripped for staff in the response layer.
- Audit log records money/stock/membership/auth writes with actor, action, before/after diff.
- Uploads validated by magic bytes and size; stored under a per-business prefix.
- OWASP security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`,
  `Permissions-Policy`) applied via middleware.

---

## 12. Project structure

```
backend/
  app/
    main.py              # FastAPI app, middleware, router mounting
    database.py          # SQLAlchemy engine/session, SQLite↔MySQL resolver
    core/                # security, permissions, metrics
    dependencies/        # auth deps, TenantContext
    models/              # SQLAlchemy models per module
    schemas/             # Pydantic schemas per module
    routers/             # FastAPI routers per module
  scripts/backup_restore.py
  tests/
frontend/
  src/
    App.jsx              # shell, hash routing, auth session
    api/                 # fetch wrappers per module
    components/          # UI per module
    index.css
docs/                  # design specs (SRS, architecture, DB, API, testing, roadmap, ...)
```

---

## 13. Known limitations

- Database schema is created with `create_all` on startup; no Alembic migration history is used yet.
  Moving to managed MySQL/Postgres in multi-instance hosting should add Alembic migrations.
- AI features require a Gemini API key; without it, the assistant/OCR degrade to deterministic
  fallbacks (`ASSISTANT_PROVIDER_DOWN`).
- Shelf-vision (YOLO) is not implemented; only the documented design exists.
- No offline support / PWA sync.
- Single-process dev setup; production hardening (Redis, object storage, email) is optional.

---

## 14. Further reading

- `docs/01-srs.md` — software requirements specification
- `docs/03-user-flows.md` — end-to-end user flows (Mermaid)
- `docs/04-architecture.md` — system architecture
- `docs/05-database.md` — database design and invariants
- `docs/06-api-spec.md` — full API specification
- `docs/09-security-and-errors.md` — security and error strategy
- `docs/11-roadmap.md` — 16-week development roadmap
- `docs/13-runbooks-and-deployment.md` — deployment, backup/restore, model cards
- `docs/README.md` — design review packet and decisions