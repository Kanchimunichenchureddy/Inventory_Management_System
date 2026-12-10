# Grocery Management System with AI (ShopSight AI)

A clean, modular, **1-to-1 full-stack** grocery store management and AI retail intelligence platform built with **FastAPI + SQLAlchemy 2.0 + Pydantic v2 + HttpOnly Cookie JWT Auth** on the backend and **React + Vite + Native Fetch API** on the frontend.

**Status: Weeks 1–16 complete and verified.**

---

## Quick Start

```bash
# 1. Start the Backend API (http://localhost:8000)
cd backend
.venv/bin/uvicorn main:app --reload --port 8000

# 2. Start the Frontend SPA (http://localhost:5173)
cd frontend
npm run dev
```

Or use the [Makefile](Makefile):
- `make setup` — install Python & Node dependencies
- `make dev-api` / `make dev-web` — run backend and frontend
- `make test` — run end-to-end pytest suite
- `make build-web` — build production frontend bundle
- `make backup` / `make restore` — run verified SQLite hot backup and restore

---

## 1-to-1 Modular Folder Structure

Every feature `<module>` maps 1-to-1 across backend and frontend:
- `backend/app/models/<module>.py` — SQLAlchemy 2.0 `Mapped` & `mapped_column` tables
- `backend/app/schemas/<module>.py` — Pydantic v2 schemas with `ConfigDict(from_attributes=True)`
- `backend/app/routers/<module>.py` — REST endpoints protected by `TenantContext` + `require_permission`
- `frontend/src/api/<module>.js` — Cookie-authenticated `authFetch()` calls (`credentials: "include"`)
- `frontend/src/components/<module>/<Module>.jsx` + `<Module>.css` — Self-contained UI & light/dark CSS

### Implemented Modules (Weeks 1–16)
- **`auth` & `businesses`**: HttpOnly cookie JWT + rotating refresh tokens with reuse detection, login rate limiting, forgot/reset password, multi-tenant workspaces, slug resolution, invitations, and `owner`/`manager`/`staff` RBAC.
- **`categories` & `products`**: Hierarchical category tree, per-tenant SKU/barcode uniqueness, URL-synced catalog search/pagination, archive semantics preserving sale history, and CSV bulk import with dry-run.
- **`inventory`**: Append-only `stock_movements` ledger with running balance, atomic conditional stock checks, manual adjustments, low-stock alerts, and zero-drift reconciliation.
- **`sales`**: Keyboard-first POS counter, multi-item cart, `Decimal` totals + tax + cost snapshots, sequential unique invoice numbers, idempotency keys, void flow, and CSV export.
- **`suppliers` & `purchases`**: Vendor CRUD & payable balances, draft/receive/cancel purchase lifecycle, `Decimal` moving-average cost updates, and reversal guards when goods were sold.
- **`expenses` & `dashboard`**: Seeded expense categories, receipt uploads, 60s TTL cached KPIs, period deltas, and Revenue vs. Spend trend chart.
- **`analytics`, `forecasts`, `anomalies`**: Dead stock preset, P&L & valuation (margin hidden from `staff`), sales heatmap, 7-day demand forecasting with sufficiency gates & WAPE backtest, and robust z-score anomaly detection with dedupe & acknowledgement.
- **`invoices`, `jobs`, `audit`, `ai_insights`, `admin`**: Human-in-the-loop Invoice OCR -> draft POs + supplier memory, retry/dead-letter/requeue jobs + notifications, 30-day owner audit feed with diffs, grounded AI Assistant (citations, number post-check, quota, cache, `503` degradation), Prometheus `/metrics`, OWASP security headers, and audited Platform Admin support access.

---

## Documentation & Runbooks

- [docs/11-roadmap.md](docs/11-roadmap.md) — 16-week development roadmap
- [docs/13-runbooks-and-deployment.md](docs/13-runbooks-and-deployment.md) — Deployment checklist, backup/restore runbook, secret rotation, dead-letter job recovery, model cards & known limitations
# Inventory_Management_System
# Inventory_Management_System
