# 06 — API Specification (`/api/v1`)

---

## 1. Conventions

| Topic | Rule |
|---|---|
| Base | `https://<host>/api/v1` — version in the path, breaking changes require `/v2` |
| Format | JSON; money fields are **strings** (`"1250.00"`) so JavaScript never parses them as float |
| Auth | `Authorization: Bearer <access_token>` (15 min). Public: register, login, refresh, forgot/reset, invitation preview, health |
| Tenant | Path carries the tenant: `/businesses/{slug}/...`. Server resolves slug → membership; a non-member gets **404**, not 403 |
| Roles | `owner` > `manager` > `staff`; permission matrix in doc 09 §2 |
| Pagination | `?page=1&page_size=20` (max 100) → `{items, page, page_size, total, total_pages}`. Ledgers use `?after=<id>&limit=` cursor pagination |
| Sorting | `?sort=-sold_at,product_name` (`-` = desc); non-whitelisted fields → 422 |
| Filtering | Explicit typed query params only (`from`, `to`, `status`, `category_id`, `q`) — no ad-hoc filter DSL |
| Dates | `from`/`to` are inclusive ISO dates in the **business timezone**; timestamps are ISO-8601 UTC |
| Idempotency | `Idempotency-Key` **required** on `POST /sales`, `/purchases`, `/expenses`, `/invoices` |
| Correlation | `X-Request-Id` echoed in response and in error bodies; generated if absent |
| Content types | `application/json`; `multipart/form-data` for `/invoices` and `/uploads`; `text/csv` for `/export` |

### 1.1 Error envelope

Every non-2xx body has exactly this shape:

```json
{
  "error": {
    "code": "INSUFFICIENT_STOCK",
    "message": "Not enough stock for 'Milk 1L': requested 3, available 1.",
    "details": [{"field": "items[1].quantity", "issue": "exceeds available 1"}],
    "request_id": "3f2a9c1e-8b6d-4c0f-9a2e-1b7d5c4a3e21"
  }
}
```

Rules: `message` is human-readable and safe to display; `code` is stable and the only thing clients
branch on; `details` is present for validation and domain conflicts; stack traces and SQL never appear.

### 1.2 Status codes used

`200` ok · `201` created · `202` accepted (async job started) · `204` no content · `400` malformed ·
`401` unauthenticated/expired · `403` authenticated but not permitted · `404` absent or not yours ·
`409` domain conflict · `410` expired invite/token · `413` payload too large · `415` unsupported file
type · `422` schema validation · `429` rate limited · `500` unexpected · `502`/`503` upstream AI/email
unavailable.

---

## 2. Auth

| Method | Path | Auth | Request | Success | Errors |
|---|---|---|---|---|---|
| POST | `/auth/register` | – | `{email, password, full_name}` | 201 `{user, access_token, refresh_token}` | 409 `EMAIL_ALREADY_REGISTERED`, 422, 429 |
| POST | `/auth/login` | – | `{email, password}` | 200 tokens + `user` | 401 `INVALID_CREDENTIALS`, 403 `ACCOUNT_DISABLED`, 429 `TOO_MANY_ATTEMPTS` |
| POST | `/auth/refresh` | refresh token | `{refresh_token}` or cookie | 200 new pair | 401 `REFRESH_INVALID`, `REFRESH_REUSE_DETECTED` |
| POST | `/auth/logout` | bearer | `{refresh_token?}` | 204 | 401 |
| POST | `/auth/forgot-password` | – | `{email}` | 202 always | 429 |
| POST | `/auth/reset-password` | – | `{token, new_password}` | 200 | 400 `RESET_TOKEN_INVALID`, 410 `RESET_TOKEN_EXPIRED` |
| GET | `/auth/me` | bearer | – | 200 `{user, memberships}` | 401 |
| PATCH | `/auth/me` | bearer | `{full_name?, phone?}` | 200 user | 422 |
| POST | `/auth/me/password` | bearer | `{current_password, new_password}` | 200 | 400 `CURRENT_PASSWORD_WRONG` |
| GET | `/me/businesses` | bearer | – | 200 `[{slug, name, role, currency, timezone}]` | 401 |
| POST | `/auth/switch-business` | bearer | `{slug}` | 200 tokens with `business_id` claim | 404 |
| POST | `/invitations/{token}/accept` | bearer | – | 200 membership | 404, 410 `INVITATION_EXPIRED`, 409 `ALREADY_A_MEMBER` |

Validation: password ≥ 10 chars, ≤ 128, not in the common-password list, must differ from email;
email RFC-ish + lowercased + ≤ 320 chars.

Login response:

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 900,
  "refresh_token": "v2.local.9f3c...",
  "user": {"public_id": "01HUSER...", "email": "priya@shop.com", "full_name": "Priya S"},
  "memberships": [{"business_slug": "priya-grocery", "role": "owner"}]
}
```

---

## 3. Businesses & members

Prefix: `/businesses/{slug}` — all require membership; permission column names the required permission.

| Method | Path | Perm | Request | Success | Errors |
|---|---|---|---|---|---|
| POST | `/businesses` | authenticated | `{name, currency, timezone, country?, phone?, email?}` | 201 `{business, settings}` | 409 `SLUG_TAKEN`, 422 |
| GET | `/businesses/{slug}` | `business:read` | – | 200 business | 404 |
| PATCH | `/businesses/{slug}` | `business:write` | partial business | 200 | 403, 404, 422 |
| GET | `/businesses/{slug}/settings` | `business:read` | – | 200 settings | 404 |
| PATCH | `/businesses/{slug}/settings` | `business:write` | partial settings | 200 | 422 `HORIZON_NOT_SUPPORTED` |
| GET | `/businesses/{slug}/members` | `member:read` | – | 200 `[{user, role, status, joined_at}]` | 403 |
| PATCH | `/businesses/{slug}/members/{user_public_id}` | `member:write` | `{role?, status?}` | 200 member | 409 `LAST_OWNER_REQUIRED`, 404 |
| POST | `/businesses/{slug}/invitations` | `member:write` | `{email, role}` | 201 invitation | 409 `INVITATION_PENDING`, 409 `ALREADY_A_MEMBER` |
| DELETE | `/businesses/{slug}/invitations/{id}` | `member:write` | – | 204 | 404 |
| GET | `/invitations/{token}` | – | – | 200 `{business_name, role, email_masked}` | 404, 410 |

Slug: generated from name + 4-char suffix, `^[a-z0-9](?:[a-z0-9-]{1,78}[a-z0-9])$`, immutable after
creation (it is in URLs and bookmarks).

---

## 4. Categories & products

| Method | Path | Perm | Request | Success | Errors |
|---|---|---|---|---|---|
| GET | `/categories` | `product:read` | `?parent_id&q` | 200 tree or flat list | – |
| POST | `/categories` | `product:write` | `{name, parent_id?, sort_order?}` | 201 | 409 `DUPLICATE_CATEGORY`, 422 `MAX_DEPTH_EXCEEDED` |
| PATCH | `/categories/{id}` | `product:write` | `{name?, parent_id?, sort_order?}` | 200 | 409, 422 `CYCLE_DETECTED` |
| DELETE | `/categories/{id}` | `product:write` | – | 204 (soft) | 409 `CATEGORY_NOT_EMPTY` |
| GET | `/products` | `product:read` | `?q&category_id&is_active&low_stock&page&page_size&sort` | 200 paginated | 422 |
| POST | `/products` | `product:write` | `ProductCreate` | 201 | 409 `SKU_TAKEN`/`BARCODE_TAKEN`, 422 |
| GET | `/products/{public_id}` | `product:read` | – | 200 product + stock | 404 |
| PATCH | `/products/{public_id}` | `product:write` | partial | 200 | 409, 404 |
| DELETE | `/products/{public_id}` | `product:write` | – | 204 (archive) | 409 `PRODUCT_HAS_OPEN_STOCK` |
| POST | `/products/import` | `product:write` | multipart CSV + `{dry_run: bool}` | 200 dry-run report / 201 summary | 413, 415, 422 |

`ProductCreate`:

```json
{
  "name": "Milk 1L",
  "sku": "SKU-0001",
  "barcode": "8901234567890",
  "category_id": 12,
  "unit": "pcs",
  "cost_price": "42.00",
  "selling_price": "55.00",
  "tax_rate": "5.00",
  "reorder_level": "10",
  "opening_stock": "24",
  "is_active": true
}
```

Rules: `selling_price ≥ 0`, `cost_price ≥ 0`, `tax_rate 0–100`, `unit ∈ {pcs, kg, g, l, ml, box, pack}`,
`name` 1–200 chars, `sku` ≤ 64 chars matching `^[A-Za-z0-9._-]+$`. `opening_stock` creates an
`opening` movement in the same transaction.

Dry-run import response:

```json
{"dry_run": true, "summary": {"total": 40, "valid": 36, "invalid": 3, "duplicates": 1},
 "rows": [{"line": 7, "status": "invalid", "errors": [{"field": "selling_price", "issue": "must be >= 0"}]}]}
```

---

## 5. Inventory

| Method | Path | Perm | Request | Success |
|---|---|---|---|---|
| GET | `/inventory/levels` | `inventory:read` | `?low_stock=true&q&category_id&page` | 200 `{items:[{product, on_hand, avg_cost, reorder_level, days_of_cover, status}]}` |
| GET | `/inventory/movements` | `inventory:read` | `?product_id&type&from&to&after&limit` | 200 cursor list with `balance_after` |
| POST | `/inventory/adjustments` | `inventory:write` | `{product_id, quantity_delta, reason, unit_cost?}` | 201 movement |
| GET | `/inventory/low-stock` | `inventory:read` | – | 200 list (same shape as levels) |

Adjustment rules: `quantity_delta ≠ 0` (checked in schema *and* by DB CHECK), `reason` 5–255 chars,
voide/negative adjustments below zero rejected with 409 `INSUFFICIENT_STOCK` unless
`allow_negative_stock`. `days_of_cover = on_hand / avg_daily_units_28d`, omitted when no recent sales.

Staff may call `levels` but `avg_cost` is stripped from the response for `staff` (field-level
authorization, implemented in the response mapper, not in the SQL).

---

## 6. Sales

| Method | Path | Perm | Request | Success | Errors |
|---|---|---|---|---|---|
| GET | `/sales` | `sale:read` | `?from&to&status&payment_method&created_by&page` | 200 paginated `{items, totals}` | 422 |
| POST | `/sales` | `sale:write` | `SaleCreate` + `Idempotency-Key` | 201 `{sale, warnings[]}` | 409 `INSUFFICIENT_STOCK`, 409 `IDEMPOTENCY_KEY_REUSED`, 409 `PRODUCT_INACTIVE`, 422 |
| GET | `/sales/{public_id}` | `sale:read` | – | 200 sale + items | 404 |
| POST | `/sales/{public_id}/void` | `sale:void` | `{reason}` | 200 voided sale | 409 `SALE_ALREADY_VOIDED`, 403 |
| GET | `/sales/export` | `sale:read` | same filters | 200 CSV | 422 |

```json
POST /api/v1/businesses/priya-grocery/sales
Idempotency-Key: 9c1b7a3e-4d2f-4a11-9e0b-1a2b3c4d5e6f

{
  "sold_at": "2026-12-07T09:41:12Z",
  "customer_id": null,
  "payment_method": "cash",
  "paid_amount": "500.00",
  "note": null,
  "items": [
    {"product_id": 101, "quantity": "2", "unit_price": "55.00", "discount_amount": "0.00"},
    {"product_id": 207, "quantity": "1.5", "unit_price": "120.00", "discount_amount": "10.00"}
  ]
}
```

```json
201 Created
{
  "public_id": "01HSALE7K...",
  "invoice_no": "INV-1042",
  "sold_at": "2026-12-07T09:41:12Z",
  "subtotal": "290.00",
  "discount_total": "10.00",
  "tax_total": "14.00",
  "total": "294.00",
  "paid_amount": "500.00",
  "change_due": "206.00",
  "status": "completed",
  "items": [
    {"product_id": 101, "product_name": "Milk 1L", "quantity": "2", "unit_price": "55.00", "line_total": "110.00"},
    {"product_id": 207, "product_name": "Basmati Rice", "quantity": "1.5", "unit_price": "120.00", "line_total": "170.00"}
  ],
  "warnings": []
}
```

Rules: 1–100 items; `quantity > 0` up to 3 dp; `unit_price ≥ 0` (client price is honoured only for
`owner`/`manager`, staff send quantities only and the server uses the catalogue price); server computes
`subtotal`, `discount_total`, `tax_total`, `total` — client-sent totals are ignored, never trusted.
`warnings` carries non-fatal notes such as "product was inactive at time of sale, reactivated".

Idempotency semantics: same key + same body hash → the original response replayed (same status, same
`invoice_no`). Same key + different body → `409 IDEMPOTENCY_KEY_REUSED`. In-progress duplicate →
`409 IDEMPOTENCY_IN_PROGRESS` with `Retry-After: 1`.

---

## 7. Customers, suppliers, purchases

| Method | Path | Perm | Notes |
|---|---|---|---|
| GET/POST | `/customers` | `customer:read` / `customer:write` | `?q` matches name/phone |
| PATCH/DELETE | `/customers/{id}` | `customer:write` | delete = soft |
| GET/POST | `/suppliers` | `supplier:read` / `supplier:write` | |
| PATCH/DELETE | `/suppliers/{id}` | `supplier:write` | |
| GET/POST | `/purchases` | `purchase:read` / `purchase:write` | `?status&supplier_id&from&to` |
| GET | `/purchases/{public_id}` | `purchase:read` | |
| POST | `/purchases/{public_id}/receive` | `purchase:write` | draft → received, moves stock, updates avg cost |
| POST | `/purchases/{public_id}/cancel` | `purchase:write` | reverses movements if received |

`POST /purchases` body: `{supplier_id, supplier_invoice_no?, purchased_at, status: "draft"|"received",
paid_amount, payment_method, items:[{product_id, quantity, unit_cost, tax_amount}]}`.
Errors: 409 `CANNOT_REVERSE_PURCHASE`, 409 `PURCHASE_ALREADY_RECEIVED`, 422.

---

## 8. Expenses

| Method | Path | Perm | Notes |
|---|---|---|---|
| GET | `/expenses` | `expense:read` | `?from&to&category_id&page` + `totals` |
| POST | `/expenses` | `expense:write` | idempotent |
| PATCH/DELETE | `/expenses/{public_id}` | `expense:write` | delete = hard delete of a non-ledger row, audited |
| GET | `/expenses/summary` | `expense:read` | `?group_by=category|month` |
| GET/POST | `/expense-categories` | `expense:read` / `expense:write` | 409 `DUPLICATE_CATEGORY` |

Staff have **no** `expense:*` permission at all → `403`, and the module is absent from their nav.

---

## 9. Dashboard & analytics

| Method | Path | Perm | Request | Response |
|---|---|---|---|---|
| GET | `/dashboard/summary` | `analytics:read` | `?period=today\|7d\|30d\|month\|custom&from&to` | revenue, gross_profit, expenses, net_profit, sales_count, avg_basket, low_stock_count, open_alerts, each with `current`, `previous`, `delta_pct` |
| GET | `/dashboard/trend` | `analytics:read` | `?granularity=day\|week\|month&from&to` | `[{bucket, revenue, profit, sales_count}]` |
| GET | `/analytics/products` | `analytics:read` | `?from&to&sort&limit&include_zero_sales=true` | units, revenue, margin, margin_pct, velocity, days_of_cover |
| GET | `/analytics/categories` | `analytics:read` | `?from&to` | revenue + share by category |
| GET | `/analytics/profit-loss` | `analytics:profit` | `?from&to` | revenue, cogs, gross_profit, expenses by category, net |
| GET | `/analytics/sales-heatmap` | `analytics:read` | `?from&to` | 7×24 matrix of revenue |
| GET | `/analytics/stock-valuation` | `analytics:read` | – | `on_hand × avg_cost` per product + total |

Every response includes `meta: {period:{from,to,timezone}, generated_at, cached: bool}` so the UI can
label numbers honestly. `staff` receive `403` for profit-loss and margin fields.

---

## 10. AI endpoints

### 10.1 Forecasting

| Method | Path | Perm | Notes |
|---|---|---|---|
| GET | `/ai/forecasts/products` | `ai:read` | `?horizon=7\|14` → latest successful run: `{run, items[], insufficient_data[], stale}` |
| POST | `/ai/forecast-runs` | `ai:write` (owner) | 202 `{run_id, status}`; idempotent per (business, horizon, day) |
| GET | `/ai/forecast-runs/{id}` | `ai:read` | `{status, progress, started_at, finished_at, error}` |
| GET | `/ai/forecast-accuracy` | `ai:read` | `{overall:{wape,mase,baseline_wape}, per_product:[...]}` |
| POST | `/ai/reorder-drafts` | `purchase:write` | Creates a **draft** purchase from suggestions (user-initiated) |

```json
200 OK  GET /ai/forecasts/products?horizon=7
{
  "run": {"id": 88, "status": "succeeded", "model_version": "lfm-1.3.0",
          "run_date": "2026-12-07", "finished_at": "2026-12-07T02:14:03Z",
          "window": {"start": "2026-10-01", "end": "2026-12-06"}, "metrics": {"wape": 0.21}},
  "stale": false,
  "items": [
    {"product_id": 101, "product_name": "Milk 1L",
     "total_expected": "41.5", "daily": [{"date": "2026-12-08", "expected": "6.1", "lower": "4.8", "upper": "7.4"}],
     "on_hand": "12", "suggested_reorder_qty": "35", "confidence": "medium",
     "explain": "Weekend uplift; 3 similar weeks used"}
  ],
  "insufficient_data": [
    {"product_id": 340, "product_name": "Saffron 1g", "reason": "needs_days", "have": 44, "need": 56}
  ]
}
```

No forecast is ever returned with `insufficient_data` merged into `items` — the UI must show them
differently, so the API separates them.

### 10.2 Anomalies

| Method | Path | Perm | Notes |
|---|---|---|---|
| GET | `/ai/anomalies` | `ai:read` | `?status=open&severity&from&to` |
| POST | `/ai/anomalies/{id}/acknowledge` | `ai:write` | `{action: "acknowledged"\|"dismissed"}` |
| GET | `/ai/anomalies/summary` | `ai:read` | counts by severity + `learning` state with days remaining |
| POST | `/ai/anomalies/detect` | `ai:write` (owner) | 202; manual re-run, idempotent per (business, day) |

### 10.3 Assistant

| Method | Path | Perm | Notes |
|---|---|---|---|
| POST | `/ai/assistant/messages` | `ai:assistant` | `{conversation_id?, content}` → 200 `{conversation_id, message, citations[], used_tools[]}`; 503 `AI_UNAVAILABLE`; 429 quota |
| GET | `/ai/assistant/conversations` | `ai:assistant` | list, capped at 20 |
| GET | `/ai/assistant/conversations/{id}` | `ai:assistant` | messages + tool traces |

```json
{"conversation_id": 41,
 "message": "You sold 214 units of Milk 1L in the last 30 days. At that pace you'll need about 50 units
             for the next 7 days, and you have 12 on hand, so ordering 35–40 covers you. Orders from
             Sharma Dairy usually arrive in 2 days.",
 "citations": [{"tool": "product_performance", "period": "2026-11-07..2026-12-06"},
               {"tool": "forecast_summary", "period": "2026-12-08..2026-12-14"},
               {"tool": "supplier_lead_time", "supplier_id": 7}],
 "used_tools": ["product_performance", "forecast_summary", "supplier_lead_time"]}
```

The `business_id` is never a model-supplied argument (doc 03 §8).

### 10.4 Vision (phase 3, experimental)

| Method | Path | Perm | Notes |
|---|---|---|---|
| POST | `/ai/vision/scans` | `ai:write` | multipart image → 202 scan |
| GET | `/ai/vision/scans/{id}` | `ai:read` | detections + `reviewed` flags |
| POST | `/ai/vision/detections/{id}/review` | `ai:write` | `{product_id?, accepted}` |

---

## 11. Invoices (OCR)

| Method | Path | Perm | Notes |
|---|---|---|---|
| POST | `/invoices` | `invoice:write` | multipart file → 201 `{document, status:"queued"}`; 415/413/422 |
| GET | `/invoices` | `invoice:read` | `?status&from&to&page` |
| GET | `/invoices/{public_id}` | `invoice:read` | includes extracted fields, confidences, line items, presigned `file_url` |
| PATCH | `/invoices/{public_id}` | `invoice:write` | user corrections to extracted header/line fields; only in `needs_review` |
| POST | `/invoices/{public_id}/confirm` | `invoice:write` | creates a **draft** purchase → 201 `{purchase}` |
| POST | `/invoices/{public_id}/retry` | `invoice:write` | 202; max 3 attempts |
| DELETE | `/invoices/{public_id}` | `invoice:write` | 204; allowed only when not confirmed |

```json
GET /invoices/01HINV... →
{
  "public_id": "01HINV...", "status": "needs_review",
  "file_url": "https://storage/...presigned...", "mime_type": "application/pdf",
  "extracted": {
    "supplier_name": "Sharma Dairy", "supplier_id": 7, "supplier_match": "history",
    "invoice_no": "SD/2026/1194", "date": "2026-12-05", "total": "18450.00"
  },
  "field_confidence": {"supplier_name": 0.97, "invoice_no": 0.88, "date": 0.94, "total": 0.61},
  "needs_attention": ["total"],
  "items": [
    {"line_no": 1, "raw_description": "MILK 1LTR", "quantity": "120", "unit_cost": "42.00",
     "line_total": "5040.00", "confidence": 0.93, "matched_product_id": 101, "match_method": "barcode"}
  ],
  "purchase_id": null
}
```

`needs_attention` is computed server-side from a per-field threshold (0.80). Confirmation is rejected
with `409 UNRESOLVED_LOW_CONFIDENCE_FIELDS` while any required field is below threshold and unedited —
a guardrail, overridable only with an explicit `{"acknowledge_low_confidence": true}`.

---

## 12. Notifications, audit, uploads

| Method | Path | Perm | Notes |
|---|---|---|---|
| GET | `/notifications` | authenticated | `?unread_only&page` → `{items, unread_count}` |
| POST | `/notifications/{id}/read` | authenticated | 204 |
| POST | `/notifications/read-all` | authenticated | 204 |
| GET/PATCH | `/me/notification-preferences` | authenticated | per-type in_app/email |
| GET | `/audit-logs` | `audit:read` (owner) | `?actor&entity_type&action&from&to` |
| POST | `/uploads/presign` | depends on target | `{kind, filename, size, content_type}` → `{upload_url, object_key}`; validates size/mime before signing |

---

## 13. Platform admin

Prefix `/admin`, requires `platform_role = admin`; separate router, separate dependency, no tenant
context.

| Method | Path | Notes |
|---|---|---|
| GET | `/admin/businesses` | `?q&status&page` → tenant health summary |
| GET | `/admin/businesses/{id}` | counts, last activity, storage usage, AI spend |
| POST | `/admin/businesses/{id}/status` | `{status: active\|suspended, reason}` — audited |
| GET | `/admin/metrics` | signups, active tenants, queue depth, job failure rate, AI error rate |
| GET | `/admin/jobs` | `?status&queue` |
| POST | `/admin/jobs/{id}/retry` | re-enqueue dead job |
| POST | `/admin/support-access` | `{business_id, reason}` → 60-min read-only grant |
| GET | `/admin/models` | registry list with metrics |
| POST | `/admin/models/{id}/activate` | promotes a model version, audited |

There is **no** admin endpoint that writes tenant business data. Enforced by a route-table test.

---

## 14. Health & operational

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/health` | – | `{status:"ok", version}` liveness, no dependencies |
| GET | `/ready` | – | DB + Redis ping; 503 with `{db:"down"}` when not ready |
| GET | `/openapi.json` | – | OpenAPI 3.1, the source for generated frontend types |

---

## 15. Rate limits

| Scope | Limit | Key |
|---|---|---|
| Login | 5 / 15 min | ip + email |
| Register | 3 / hour | ip |
| Password reset | 3 / hour | email |
| Authenticated API | 600 / min | user |
| Heavy reads (analytics, export) | 60 / min | user |
| AI assistant | 30 / hour, 300 / day | business (configurable) |
| Uploads | 30 / hour | user |

`429` includes `Retry-After` and `error.code = RATE_LIMITED`.
