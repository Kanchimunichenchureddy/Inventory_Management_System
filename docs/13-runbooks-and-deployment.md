# 13 — Runbooks, Model Cards & Deployment Guide

This guide covers everything needed for another developer to run, operate, back up, and troubleshoot the **Grocery Management System with AI** in production.

---

## 1. Architecture Summary (1-to-1 Modular Full-Stack)

Every domain feature maps 1-to-1 across five files:
1. `backend/app/models/<module>.py` — SQLAlchemy 2.0 `Mapped` / `mapped_column` table(s)
2. `backend/app/schemas/<module>.py` — Pydantic v2 validation & `ConfigDict(from_attributes=True)` responses
3. `backend/app/routers/<module>.py` — FastAPI routes guarded by `require_permission(...)` & `TenantContext`
4. `frontend/src/api/<module>.js` — Cookie-authenticated `authFetch()` calls (zero `fetch()` inside `.jsx`)
5. `frontend/src/components/<module>/<Module>.jsx` + `<Module>.css` — UI component & light/dark styles

### Modules Implemented
`auth`, `admin`, `businesses`, `dashboard`, `analytics`, `forecasts`, `anomalies`, `categories`, `products`, `inventory`, `sales`, `suppliers`, `purchases`, `invoices`, `expenses`, `jobs`, `audit`, `ai_insights`.

---

## 2. Deployment & Release Checklist

1. **Environment Configuration** (`backend/.env` & `frontend/.env`):
   - Generate a strong `SECRET_KEY`: `openssl rand -hex 32`
   - Set `COOKIE_SECURE=true` behind HTTPS in production.
   - Set `ADMIN_EMAILS=admin@yourdomain.com` to grant Platform Admin access on registration.
   - Optionally set `REDIS_URL=redis://...` for shared 60s dashboard caching.
2. **Build & Start**:
   ```bash
   make setup
   make build-web
   cd backend && .venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
   ```
   Or via container:
   ```bash
   docker build -t grocery-ai-api ./backend
   docker run -p 8000:8000 --env-file backend/.env grocery-ai-api
   ```
3. **Observability**:
   - Liveness: `GET /health` -> `{"status": "ok"}`
   - Prometheus Metrics: `GET /metrics` (`http_requests_total`, `http_errors_5xx_total`, `http_request_avg_duration_ms`, `job_queue_depth`, `job_dead_letter_total`)

---

## 3. Operational Runbooks

### Runbook A — Backup & Restore
- **Take a hot online backup** (safe while API is running; writes `.sha256` checksum):
  ```bash
  cd backend
  .venv/bin/python scripts/backup_restore.py backup --db grocery_ai.db --out backups/grocery_$(date +%F).db
  ```
- **Verify & restore from backup**:
  ```bash
  # Stop API workers first, then run:
  cd backend
  .venv/bin/python scripts/backup_restore.py restore --backup backups/grocery_2026-12-08.db --db grocery_ai.db
  ```
  The restore script checks the SHA-256 checksum and `PRAGMA integrity_check` before atomically replacing the database file.

### Runbook B — Rotate `SECRET_KEY`
1. Update `SECRET_KEY` in `backend/.env` with a fresh `openssl rand -hex 32` value.
2. Restart the FastAPI process.
3. Existing short-lived access cookies (`15m`) become invalid and clients automatically refresh or re-authenticate cleanly; refresh tokens are opaque SHA-256 hashes in the DB and remain valid until expiry or logout.

### Runbook C — Requeue Dead-Letter Jobs
1. Inspect dead-letter jobs via UI (**Async Jobs & Notifications**) or `GET /jobs/`.
2. Fix the underlying cause (e.g. product data issue).
3. Retry from API: `POST /jobs/{job_id}/retry` (resets status to `queued` and executes the job).

### Runbook D — Platform Admin Support Access
1. Sign in as a `ADMIN_EMAILS` user -> Platform Admin Console appears.
2. Submit `POST /admin/support-access` with `business_id`, mandatory `reason`, and `duration_minutes` (5–120).
3. Access is logged to the tenant's `AuditLog` (`support_access.grant`) and automatically expires or can be revoked immediately via `POST /admin/support-access/{grant_id}/revoke`.

---

## 4. Model Cards & Known Limitations

| Capability | Model / Method | Gates & Safeguards | Known Limitations |
|---|---|---|---|
| **Demand Forecasting** (`forecasts`) | `seasonal_trend_v1` (weekday seasonal index + trailing avg + damped slope) vs `naive_7d_avg` | Requires `>= 14` days span and `>= 5` active sales days; excluded items listed explicitly | Assumes recent 180-day pattern; sudden promotional spikes widen prediction intervals |
| **Anomaly Detection** (`anomalies`) | Median + MAD Modified Robust Z-Score (`z >= 3.0` expense spike, `z <= -2.5` revenue drop) | `>= 7` baseline days warm-up gate; dedupe upsert prevents alert storms | Single-store daily aggregation; intra-day spikes appear on daily close |
| **Invoice OCR** (`invoices`) | Deterministic JSON & structured text parser + `SupplierAliasMemory` | Flags confidence `< 0.75`; checks `lines + tax == total`; **always outputs `draft` PO** | Binary images without embedded text fall into `failed` with manual fallback/retry |
| **Grounded Assistant** (`ai_insights`) | Role-filtered tool catalogue + deterministic number post-check | `staff` financial/anomaly probes refused; `503` degradation leaves POS/app working | Answers only questions covered by live store tools; no external web speculation |

---

## 5. Pilot Onboarding & Week 16 Retro

- **Seed-Free Onboarding**: New shop owners register via `POST /auth/register`, receive an initialized `Business` + `owner` membership in one transaction, add their first product, and record their first POS sale in under 2 minutes.
- **What to Improve Next**:
  - Add Alembic migrations if migrating from SQLite to managed MySQL 8.0 / PostgreSQL in multi-instance cloud hosting.
  - Connect an external S3 bucket (`S3_BUCKET`) for multi-replica receipt/invoice file storage and an external LLM vision OCR provider for photographed paper receipts.
