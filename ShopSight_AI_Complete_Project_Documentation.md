# ShopSight AI — Complete Project Documentation

**Project Name:** Grocery Management System with AI (ShopSight AI)  
**Version:** 1.0.0  
**Status:** Implemented and runnable (FastAPI backend + React/Vite frontend)  
**Generated:** December 25, 2026  

---

## 1. Problem Statement

Small retail and grocery shops (grocery stores, pharmacies, hardware shops, boutiques, cafés) typically run on paper notebooks, ad-hoc spreadsheets, or WhatsApp supplier orders. Owners know their shop intuitively, yet cannot reliably answer four Tuesday-morning questions that decide monthly profitability:

1. **What is actually selling, and what is dead stock sitting on the shelf?**
2. **What will run out next week, and how much should be ordered?**
3. **Where did the money go — margin leakage, odd expenses, discounts not sanctioned?**
4. **Is the number in the notebook even right?**

---

## 2. Proposed Solution

**ShopSight AI** is a multi-tenant web application that centralizes daily retail operations (catalog, append-only stock ledger, POS sales, suppliers, purchase orders, invoice OCR, and expenses) and adds **AI retail intelligence strictly grounded in the shop's own transaction data**.

- Every AI assistant response cites verbatim numbers and tool outputs from the active shop (`STORE_DATA`).
- Invoice OCR creates a **draft purchase** for human review — never auto-posting blindly to stock.
- When the Gemini API is unavailable (or no key is set), AI endpoints degrade gracefully to deterministic fallbacks (`ASSISTANT_PROVIDER_DOWN`) so core sales and inventory workflows never break.

---

## 3. Project Scope (v1)

### In-Scope (Implemented)
- Multi-tenant workspaces (one user can belong to multiple shops)
- Hierarchical product catalog, categories, SKU/barcode uniqueness, CSV bulk import (dry-run)
- Append-only stock ledger (`StockMovement`) + cached `StockLevel` + low-stock alerts + reconciliation
- POS counter checkout, server-computed totals, gap-free invoice numbers, idempotency keys
- Suppliers, purchase orders (`draft` → `received` → `cancelled`), moving-average cost, safety reversal guards
- Expenses tracking, seeded categories, receipt attachments
- KPI dashboard, product/category analytics, P&L summary, stock valuation, heatmap
- 7/14-day demand forecasting with `insufficient_data` honesty & reorder suggestions
- Robust z-score anomaly detection alerts with acknowledgement
- Multimodal Gemini Invoice OCR → side-by-side review → draft purchase
- Grounded Gemini AI assistant with role-filtered read-only tools & quota cap
- Background jobs, notifications, append-only audit log, and platform admin console

### Explicit Non-Goals (Out of Scope for v1)
- Not an accounting package (no double-entry ledger, tax filing, or bank reconciliation)
- Not an e-commerce storefront (no customer-facing checkout)
- Not multi-currency (one currency per business, fixed at creation)
- Not payroll, CRM pipelines, or manufacturing/BOM
- Not offline-first PWA with sync (connectivity required)
- Shelf-vision (YOLO) is documented design only and not implemented

---

## 4. Actors & Role-Based Access Control (RBAC)

Enforced server-side via `PERMISSION_MATRIX` in `backend/app/core/permissions.py`:

| Actor | Role Key | Default Access & Restrictions |
|---|---|---|
| **Visitor** | *(unauthenticated)* | Register, log in, request/reset password |
| **Business Owner** | `owner` | Full access inside business: settings, members, managers, audit logs, AI, finance, sales, stock, delete |
| **Manager** | `manager` | Catalog, sales, purchases, expenses, invoices, analytics, AI, forecasts, anomalies; can invite/manage staff (cannot manage settings, audit, or managers) |
| **Sales Staff** | `sales_staff` / `staff` | POS sales creation & read, view products/categories/stock & stock-scoped AI (no cost/price, expenses, profit, or admin) |
| **Inventory Staff** | `inventory_staff` | Stock levels, adjustments, reconcile, purchase receiving, suppliers & invoice reads (no expenses, profit, or manager settings) |
| **Platform Admin** | `ADMIN_EMAILS` flag | Tenant list & health, job queue, time-boxed read-only support access grants (no direct write to tenant business data) |

---

## 5. System Architecture

```text
Browser (React 18 + Vite SPA, Hash Routing, TanStack Query, Zod, Tailwind CSS)
   │  HTTPS /api/v1 & /auth  (HttpOnly cookies / Bearer JWT)
   ▼
FastAPI + Uvicorn (:8000)
   ├── Middleware: X-Request-Id, OWASP Security Headers, Prometheus Metrics (/metrics)
   ├── Dependencies: get_db() -> get_current_user() -> TenantContext -> require_permission()
   ├── 18 Modular Routers + Pydantic v2 Schemas + Business Logic
   ├── SQLAlchemy 2.0 ORM  ──► SQLite (grocery_ai.db, WAL, FK ON)  ↔  MySQL 8.0 (PyMySQL)
   ├── Optional Redis 7    ──► 60s TTL shared dashboard cache (if REDIS_URL set)
   ├── File Storage        ──► Local disk / MinIO S3 (magic-byte + size validated)
   └── Optional Gemini API ──► gemini-2.5-flash (+ fallback chain) for Assistant & Invoice OCR
```

### Request Lifecycle
`HTTP` → `Middleware (request ID, security headers, metrics)` → `Router (Pydantic v2 validation)` → `get_db()` → `get_current_user()` → `TenantContext + require_permission()` → `Handler / Transaction` → `SQLAlchemy (scoped by business_id)` → `JSON response (string money fields)`

---

## 6. End-to-End User Flows

1. **First-Run Onboarding:** Register (`/auth/register`) → Business auto-created with `owner` role + HttpOnly auth cookies → Add products (manual or CSV dry-run) → Writes `opening_stock` ledger movement → Record first sale.
2. **Daily POS Sale (Hot Path):** Search product by name/SKU/barcode → Add to cart (preview total only) → `POST /sales` with `Idempotency-Key` → Single atomic transaction (validate stock, compute server total, allocate invoice #, write sale + items + ledger movement + audit) → Toast + 10s Undo (voids sale). Returns `409 INSUFFICIENT_STOCK` if out of stock.
3. **Purchase Receiving & Reversal Guard:** Create draft PO → Mark received (writes `purchase` movements + updates moving-average cost) → Cancelling a received PO writes reversing movements, but is refused if goods were already sold below the reversal quantity.
4. **Invoice OCR → Draft PO:** Upload PDF/JPG/PNG (≤ 10 MB) → Magic-byte validation → Gemini multimodal OCR extracts supplier, invoice #/date, totals, line items → Side-by-side human review (low confidence highlighted) → Confirm creates a **draft** purchase only.
5. **Grounded AI Assistant & Token Refresh:** Ask natural language question → Whitelisted role-filtered read-only tools scoped to business → Gemini answers verbatim from `STORE_DATA` JSON with tool citations (`503` if LLM unavailable). Access JWT expires in 15 min → rotates opaque 7-day refresh token; reuse triggers family revocation (`REFRESH_REUSE_DETECTED`).

---

## 7. Tech Stack & Tooling

- **Backend:** FastAPI (`>=0.115.0`), Uvicorn (`>=0.30.0`), SQLAlchemy 2.0 (`>=2.0.35`), PyMySQL (`>=1.1.0`), Pydantic v2 (`>=2.9.0`), PyJWT (`>=2.9.0`), Argon2id (`argon2-cffi>=23.1.0`), `httpx>=0.27.0`, `python-dotenv>=1.0.1`, `cryptography>=43.0.0`, `pytest>=8.3.0`.
- **Frontend:** React 18 (`^18.3.1`), Vite 5 (`^5.4.8`), TanStack React Query (`^5.59.0`), React Router (`^6.26.2`), Zod (`^3.23.8`), Tailwind CSS (`^3.4.13`), Vitest (`^2.1.1`), ESLint.
- **AI & Intelligence:** Google Gemini REST API (`gemini-2.5-flash` with model fallback chain in `backend/app/core/gemini.py`), deterministic offline fallback.
- **Infrastructure (`docker-compose.yml`):** MySQL 8.0, Redis 7-alpine, MinIO (S3 API), MailHog (SMTP test UI), FastAPI container, Node 22 Vite frontend container.
- **CLI Commands (`Makefile`):** `make setup`, `make dev-api`, `make dev-web`, `make build-web`, `make test`, `make backup`, `make restore`.

---

## 8. Complete Module-to-File Mapping (All 18 Modules)

| # | Module | Purpose & Key Features | Backend Files (`backend/app/`) | Frontend Files (`frontend/src/`) |
|---|---|---|---|---|
| 1 | `auth` | Register, login (rate-limited), refresh rotation, reuse detection, logout, forgot/reset password, `/me` | `routers/auth.py`, `models/user.py`, `schemas/auth.py`, `schemas/user.py` | `components/auth/` (`Login`, `Register`, `ForgotPassword`), `api/auth.js` |
| 2 | `businesses` | Multi-tenant workspaces, slug resolution, members, invitations, roles, tax/settings | `routers/businesses.py`, `models/business.py`, `schemas/business.py` | `components/businesses/`, `api/businesses.js` |
| 3 | `categories` | Hierarchical category tree (max depth 3), unique per `(business, parent)` | `routers/categories.py`, `models/category.py`, `schemas/category.py` | `components/categories/`, `api/categories.js` |
| 4 | `products` | Catalog CRUD, SKU/barcode uniqueness, archive, search/filter, CSV import (dry-run) | `routers/products.py`, `models/product.py`, `schemas/product.py` | `components/products/`, `api/products.js` |
| 5 | `inventory` | `StockLevel` cache + append-only `StockMovement` ledger, adjustments, low-stock, reconcile | `routers/inventory.py`, `models/inventory.py`, `schemas/inventory.py` | `components/inventory/`, `api/inventory.js` |
| 6 | `sales` | POS counter, cart, server totals, tax, gap-free invoices, void/undo, idempotency, CSV export | `routers/sales.py`, `models/sale.py`, `schemas/sale.py` | `components/sales/`, `api/sales.js` |
| 7 | `suppliers` | Vendor directory CRUD, contact details, payment terms | `routers/suppliers.py`, `models/supplier.py`, `schemas/supplier.py` | `components/suppliers/`, `api/suppliers.js` |
| 8 | `purchases` | Purchase orders (`draft → received → cancelled`), moving-avg cost, reversal safety guards | `routers/purchases.py`, `models/purchase.py`, `schemas/purchase.py` | `components/purchases/`, `api/purchases.js` |
| 9 | `expenses` | Expense CRUD, seeded categories, receipt attachments | `routers/expenses.py`, `models/expense.py`, `schemas/expense.py` | `components/expenses/`, `api/expenses.js` |
| 10 | `dashboard` | KPI cards, revenue/profit trends, period deltas | `routers/dashboard.py`, `models/dashboard.py`, `schemas/dashboard.py` | `components/dashboard/`, `api/dashboard.js` |
| 11 | `analytics` | Product/category performance, velocity, days of cover, P&L, stock valuation, heatmap | `routers/analytics.py`, `models/analytics.py`, `schemas/analytics.py` | `components/analytics/`, `api/analytics.js` |
| 12 | `forecasts` | 7/14-day demand forecasts, confidence bands, `insufficient_data` honesty, reorder suggestions | `routers/forecasts.py`, `models/forecast.py`, `schemas/forecast.py` | `components/forecasts/`, `api/forecasts.js` |
| 13 | `anomalies` | Robust z-score alerts (revenue, expense, margin, negative stock), acknowledge/dismiss | `routers/anomalies.py`, `models/anomaly.py`, `schemas/anomaly.py` | `components/anomalies/`, `api/anomalies.js` |
| 14 | `invoices` | Upload (≤10MB), magic-byte validation, Gemini OCR, review UI, confirm → draft PO | `routers/invoices.py`, `models/invoice.py`, `schemas/invoice.py` | `components/invoices/`, `api/invoices.js` |
| 15 | `jobs` | Background job queue status, `JobRun` retry triggers, in-app `Notification` feed | `routers/jobs.py`, `models/job.py`, `schemas/job.py` | `components/jobs/`, `api/jobs.js` |
| 16 | `audit` | Append-only audit log with actor, action, entity & before/after diffs | `routers/audit.py`, `models/audit.py`, `schemas/audit.py` | `components/audit/`, `api/audit.js` |
| 17 | `ai_insights` | Grounded Gemini AI assistant, role-filtered read-only tools, citations, history & quota | `routers/ai_insights.py`, `models/ai_insight.py`, `schemas/ai_insight.py` | `components/ai_insights/`, `api/ai_insights.js` |
| 18 | `admin` | Platform admin console: tenants, health, suspend/reactivate, `SupportAccessGrant` | `routers/admin.py`, `models/admin.py`, `schemas/admin.py` | `components/admin/`, `api/admin.js` |

### Shared Core & Infrastructure Files
- `backend/app/main.py` — FastAPI app, middleware, router mounting
- `backend/app/database.py` — SQLAlchemy engine/session (`SQLite` ↔ `MySQL`)
- `backend/app/core/security.py`, `permissions.py`, `gemini.py`, `metrics.py`
- `backend/app/dependencies/auth.py` — `TenantContext` & auth guards
- `backend/scripts/backup_restore.py` — SQLite hot backup/restore CLI
- `frontend/src/App.jsx`, `App.css`, `index.css`, `package.json`
- `db/schema.sql`, `docker-compose.yml`, `Makefile`, `.env.example`

---

## 9. Database, Security & API Highlights

- **Database:** SQLite default (`backend/grocery_ai.db`, WAL mode, foreign keys on) or MySQL 8.0 via `DATABASE_URL`. Auto-created via `Base.metadata.create_all` on startup.
- **Core Entities:** `users`, `refresh_tokens`, `password_reset_tokens`, `businesses`, `business_members`, `business_invitations`, `categories`, `products`, `stock_levels`, `stock_movements`, `sales`, `sale_items`, `invoice_sequences`, `suppliers`, `purchases`, `expenses`, `expense_categories`, `dashboard_targets`, `analytics_presets`, `ai_insights`, `assistant_conversations`, `forecast_runs`, `forecast_points`, `forecast_exclusions`, `anomaly_alerts`, `invoice_uploads`, `supplier_alias_memory`, `job_runs`, `notifications`, `audit_logs`, `support_access_grants`.
- **Security:** Argon2id hashing; login rate-limit (5/60s); HttpOnly/SameSite=Lax cookies; refresh rotation + family reuse revocation; `TenantContext` isolation (404 to non-members); server-side RBAC; staff field stripping; append-only audit logs; magic-byte upload validation; OWASP security headers.
- **API Conventions:** `/api/v1` & `/auth`; `?page&page_size` (max 100); money serialized as strings; `Idempotency-Key` on writes; unified error envelope `{error: {code, message, details, request_id}}`; `/health`, `/docs`, `/redoc`.

---

## 10. Known Limitations & Next Steps

1. **Alembic Migrations:** Dev currently uses `Base.metadata.create_all`; add Alembic migrations before multi-instance production hosting.
2. **Automated Tests:** `backend/tests/` currently has no test files on disk — add pytest suites covering auth, RBAC matrix, cross-tenant isolation, and stock ledger invariants.
3. **Gemini API Key:** Live assistant & OCR require `GEMINI_API_KEY` in `backend/.env`; without it, deterministic fallbacks run.
4. **Deferred v1 Items:** Shelf-vision (YOLO) is design-only; no offline PWA sync or multi-currency support.
