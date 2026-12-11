# 09 — Security & Error-Handling Strategy

---

## 1. Threat model (what we are actually defending against)

| # | Threat | Impact | Control |
|---|---|---|---|
| T1 | Cross-tenant data access (bug or malicious) | Existential — ends the product's trust | Repository-level scoping, 404-not-403, isolation test matrix |
| T2 | Stolen access/refresh token | Account takeover | 15-min access TTL, rotating refresh with reuse detection, revocable families |
| T3 | Credential stuffing | Account takeover | Argon2id, rate limits, generic errors, lockout |
| T4 | Staff escalating to owner functionality | Fraud (hidden discounts, fake expenses) | Server-side permission checks on every route, not UI hiding |
| T5 | Malicious upload (web shell, polyglot, EXIF payload) | RCE or XSS via served file | Magic-byte sniff, re-encode images, random object keys, presigned URLs, no execution path |
| T6 | SQL injection | Full compromise | SQLAlchemy bound parameters only; no string-built SQL; raw SQL reviewed |
| T7 | Prompt injection via invoice/user question | Assistant exfiltrates or fabricates | No `business_id` in tool args, read-only tools, schema-constrained output, injection notice in prompt |
| T8 | Idempotency abuse / replay | Duplicate financial records | Key + body hash, DB unique constraint, 24 h expiry |
| T9 | Enumeration (ids, emails, slugs) | Privacy leak | ULIDs, generic auth errors, 404 for unauthorized resources |
| T10 | Denial of wallet (LLM/OCR abuse) | Cost | Per-business quotas, per-user rate limits, file size caps |
| T11 | Insider admin access | Privacy breach | Admin cannot write tenant data; support access is time-boxed, reasoned, audited |
| T12 | Secret leakage in logs/errors | Broad compromise | Redaction filter, envelope with fixed fields, no `detail` passthrough of exceptions |

---

## 2. Roles and permissions

Roles are per business (`business_members.role`). A permission is a string the server checks; the
frontend's `permissionsFor(role)` mirrors this table exactly.

| Permission | owner | manager | staff |
|---|:--:|:--:|:--:|
| `business:read` | ✓ | ✓ | ✓ |
| `business:write` | ✓ | – | – |
| `member:read` / `member:write` | ✓ | – | – |
| `product:read` | ✓ | ✓ | ✓ |
| `product:write` | ✓ | ✓ | – |
| `inventory:read` | ✓ | ✓ | ✓ |
| `inventory:write` | ✓ | ✓ | – |
| `sale:read` | ✓ | ✓ | ✓ |
| `sale:write` | ✓ | ✓ | ✓ |
| `sale:void` | ✓ | ✓ | – |
| `customer:read` / `customer:write` | ✓ | ✓ | read only |
| `supplier:read` / `supplier:write` | ✓ | ✓ | – |
| `purchase:read` / `purchase:write` | ✓ | ✓ | – |
| `expense:read` / `expense:write` | ✓ | ✓ | – |
| `analytics:read` | ✓ | ✓ | ✓ (no cost/margin) |
| `analytics:profit` | ✓ | ✓ | – |
| `ai:read` | ✓ | ✓ | – |
| `ai:write` | ✓ | ✓ | – |
| `ai:assistant` | ✓ | ✓ | – |
| `invoice:read` / `invoice:write` | ✓ | ✓ | – |
| `audit:read` | ✓ | – | – |
| `business:delete` | ✓ | – | – |

Two distinct mechanisms, often confused:
1. **Route permission** (`require_permission(...)`) — can I call this at all? → 403.
2. **Field visibility** — may I see this field? `cost_price`, `unit_cost_snapshot`, margin
   percentages, and `avg_cost` are stripped for `staff` in the **response mapper**, not the SQL, so
   the same query serves all roles and there is one place to audit.

Three rules that keep this honest:
- A staff user calling an expense endpoint directly gets 403 even though the nav hides it (tested for
  every endpoint × every role: the permission matrix test in doc 10).
- Role is read from `business_members` on every request; the JWT claim is informational. Changing a
  member's role takes effect on their next request, not on token expiry.
- Removing a member invalidates nothing in their token, but the membership lookup fails → 404 for every
  tenant route immediately.

---

## 3. Authentication

| Aspect | Decision |
|---|---|
| Password hash | Argon2id, `time_cost=3, memory_cost=64MiB, parallelism=4` (tuned once on target hardware; parameters stored in the hash so they can be raised later) |
| Password policy | ≥ 10 chars, ≤ 128, not in the top-10k common list, not equal to email/name |
| Login timing | Always perform a dummy Argon2 verification when the user is missing, so response time doesn't reveal existence |
| Access token | JWT HS256, 15 min, claims `sub` (user public_id), `jti`, `exp`, `iat`, `biz` (active business), `role`; signed with a ≥ 32-char secret |
| Refresh token | Opaque random 256-bit, stored SHA-256 hashed, 7 days, rotated on every use, grouped in a `family_id` |
| Reuse detection | Presenting an already-used refresh token revokes the entire family and forces re-login |
| Storage in browser | Access token in memory (module variable); refresh in `HttpOnly; Secure; SameSite=Lax` cookie scoped to `/api/v1/auth` |
| Logout | Revokes the refresh family in DB + adds `jti` to a Redis revocation set for the access TTL (instant effect without a per-request DB hit) |
| Password reset | 32-byte random, hashed in DB, 30 min, single use, invalidates all refresh families on success |
| Email verification | Required before inviting members; not required to record the first sale (friction vs. security trade-off, stated deliberately) |
| 2FA | P2, TOTP, enforced for platform admins when implemented |

Session claims are **never** trusted for authorization decisions beyond identifying the user; role and
tenant come from the database.

---

## 4. Tenant isolation enforcement

```
path slug ──► resolve business (404 if absent)
          ──► SELECT business_members WHERE business_id=? AND user_id=? AND status='active'
          ──► TenantContext(business_id, user_id, role, permissions)
          ──► TenantRepository(ctx)  ← refuses to build a query without ctx
          ──► every WHERE includes business_id = ctx.business_id
```

Non-negotiables:
- `business_id` never appears in a request body, query parameter, or model tool argument.
- `TenantRepository.__init__` raises if `ctx` is missing — a developer cannot accidentally construct an
  unscoped repository.
- Cross-tenant references are validated on write: `product_id` in a sale must belong to the same
  business; the FK alone does not enforce that, so the service checks ownership and returns
  `404 RESOURCE_NOT_FOUND` (a 403 would confirm the row exists elsewhere).
- Platform admin uses a separate repository with `# tenant-scope-exempt` and its own test.

A subtle case worth naming: a *child* row (`sale_items`) carries `business_id` denormalized. That is
deliberate — it makes tenant-scoped reporting a single-table scan on the child and lets a mis-joined
parent be caught by an assertion that `sale_items.business_id == sales.business_id` inside the create
path.

---

## 5. Input validation

| Input | Control |
|---|---|
| JSON bodies | Pydantic v2, `model_config = ConfigDict(extra='forbid')` — unknown fields are a 422, not a silent drop |
| Numbers | `condecimal(max_digits=14, decimal_places=2)`, `gt=0` where required; no floats anywhere in the money path |
| Strings | Explicit `max_length` on every field; strips control characters; no HTML allowed |
| Enums | Literal types; anything else is 422 |
| Dates | Parsed as dates; future `sold_at` beyond +1 day rejected (clock skew allowance); `from ≤ to` |
| Arrays | `min_length`/`max_length` (sale items 1–100, import ≤ 5,000 rows) |
| Query params | Typed, whitelisted sort fields, `page_size ≤ 100` |
| Path params | `public_id` validated as ULID shape; `slug` regex |
| CSV import | Parsed with a strict schema, cell length caps, formula-injection prefix stripped (`=`, `+`, `-`, `@` at cell start → prefixed with `'`) |

---

## 6. File upload safety

1. **Size** — enforced at the reverse proxy *and* in the app (10 MB); 413 before reading the body into
   memory where possible.
2. **Type** — declared content type is advisory only; magic bytes via `python-magic` must match an
   allowlist (PDF, JPEG, PNG, WebP). Extension is irrelevant.
3. **Images** — decoded with Pillow (`verify()` then re-open), re-encoded to strip EXIF/ICC/embedded
   scripts, dimension caps (min 200px, max 8000px), animated formats rejected. Re-encoding neutralizes
   polyglot files: whatever the input claimed to be, we store a clean JPEG/PNG/WebP.
4. **PDFs** — page count ≤ 5, rendering happens in a worker with a timeout; encrypted PDFs rejected with
   a clear message.
5. **Storage** — random object key under the tenant prefix; never a user-supplied filename in a path;
   served only via 5-minute presigned GET after an authorization check; `Content-Disposition:
   attachment` and `X-Content-Type-Options: nosniff` on any download.
6. **Virus scan** — hook (`ScanService`) that is a no-op in dev and ClamAV in prod; a positive result
   quarantines the object and fails the job with `FILE_REJECTED`.
7. **Quota** — per-business storage cap and uploads/hour rate limit.

---

## 7. Error handling

### 7.1 Exception hierarchy → HTTP

```
DomainError                     (base, has code + message + details)
├── ValidationError        422  (schema/domain validation beyond Pydantic)
├── NotFoundError          404
├── ForbiddenError         403
├── ConflictError          409   (SkuTaken, InsufficientStock, SaleAlreadyVoided, LastOwnerRequired…)
├── ExpiredError           410   (invitation/reset token)
├── RateLimitedError       429   (+ Retry-After)
├── UnsupportedMediaError  415
├── PayloadTooLargeError   413
├── UpstreamUnavailable    502/503 (AI, OCR, email)
└── InternalError          500   (logged with request_id, message never included)
```

Services raise these; routers never raise `HTTPException` themselves. One exception handler renders the
envelope, logs at the right level (4xx = info, 5xx = error with stack trace server-side only), and
increments the metric for the code.

### 7.2 Error code catalogue (stable contract)

`VALIDATION_ERROR`, `INVALID_CREDENTIALS`, `ACCOUNT_DISABLED`, `TOKEN_EXPIRED`, `TOKEN_INVALID`,
`REFRESH_INVALID`, `REFRESH_REUSE_DETECTED`, `EMAIL_ALREADY_REGISTERED`, `RESET_TOKEN_INVALID`,
`RESET_TOKEN_EXPIRED`, `INVITATION_EXPIRED`, `ALREADY_A_MEMBER`, `LAST_OWNER_REQUIRED`, `FORBIDDEN`,
`PERMISSION_DENIED`, `BUSINESS_SUSPENDED`, `NOT_FOUND`, `SKU_TAKEN`, `BARCODE_TAKEN`,
`DUPLICATE_CATEGORY`, `CATEGORY_NOT_EMPTY`, `MAX_DEPTH_EXCEEDED`, `CYCLE_DETECTED`, `PRODUCT_INACTIVE`,
`INSUFFICIENT_STOCK`, `SALE_ALREADY_VOIDED`, `PURCHASE_ALREADY_RECEIVED`, `CANNOT_REVERSE_PURCHASE`,
`IDEMPOTENCY_KEY_REUSED`, `IDEMPOTENCY_IN_PROGRESS`, `UNSUPPORTED_FILE_TYPE`, `FILE_TOO_LARGE`,
`FILE_REJECTED`, `UNRESOLVED_LOW_CONFIDENCE_FIELDS`, `AI_UNAVAILABLE`, `AI_QUOTA_EXCEEDED`,
`RATE_LIMITED`, `INTERNAL_ERROR`.

Adding a code is a frontend-visible API change: it goes in the spec first.

### 7.3 Database error mapping

| MySQL | Mapped |
|---|---|
| 1062 duplicate key | `409` with the domain-specific code (parsed from the constraint name) |
| 1213 deadlock / 1205 lock timeout | retried up to 2 times with jitter, then `409 CONFLICT_RETRY` |
| 1406 data too long | `422` (should be caught by Pydantic first; if it isn't, that's a bug) |
| 3819 CHECK violation | `422` — the schema is the last line of defence, not the only one |
| 1452 FK violation | `422` or `404` depending on the reference |
| anything else | `500` + alert |

---

## 8. Idempotency and retries

- Required `Idempotency-Key` (client-generated UUIDv4) on `POST /sales`, `/purchases`, `/expenses`,
  `/invoices`.
- Row inserted at the start of the transaction: `(business_id, user_id, idem_key)` unique. Duplicate
  in-flight → `409 IDEMPOTENCY_IN_PROGRESS`. Completed → replay stored status + body.
- Same key with a different request hash → `409 IDEMPOTENCY_KEY_REUSED` (a client bug or an attack;
  both deserve a loud error).
- Background jobs: exponential backoff with jitter, max attempts per queue, dead-letter state, and a
  reconciler that re-enqueues rows stuck in `queued` > 5 minutes. Job handlers are idempotent by
  unique key (forecast run per day, alert per day, OCR result per document).

---

## 9. Transport and browser hardening

- HTTPS only; HSTS `max-age=31536000; includeSubDomains`.
- `Content-Security-Policy: default-src 'self'; img-src 'self' data: https://<storage-host>; connect-src 'self' https://<api-host>; script-src 'self'; frame-ancestors 'none'`
- `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
  `Permissions-Policy` deny camera except on the vision upload route.
- CORS: explicit origin allowlist, `allow_credentials=True` only for the refresh endpoint, `OPTIONS`
  preflight caching 600 s. No wildcard with credentials, ever.
- CSRF: the refresh endpoint uses a double-submit token; all other mutations are bearer-token only
  (not cookie-authenticated), so they are not CSRF-able.
- `SameSite=Lax` on the refresh cookie; the refresh cookie path is narrow.
- No secrets, no tokens, and no internal hostnames in client bundles; `VITE_*` limited to API base URL.

---

## 10. Logging, audit and privacy

- Structured logs with `request_id`, `user_id`, `business_id`; never log request bodies for auth,
  password, invoice, or assistant routes.
- Redaction filter on keys matching `password|token|secret|api_key|authorization|cookie`.
- `audit_logs` records: `auth.login`, `auth.login_failed`, `auth.password_change`, `member.add/remove/
  role_change`, `business.update`, `product.create/update/archive`, `sale.create/void`,
  `purchase.create/receive/cancel`, `expense.create/update/delete`, `inventory.adjust`,
  `invoice.confirm`, `admin.*`, `support_access.grant/read`.
- Audit diffs store changed fields only, with `password_hash`, tokens, and file contents excluded.
- Retention: audit 24 months; assistant messages 30 days; `job_runs` 90 days; expired
  `idempotency_keys` purged daily.
- Data subject export (P1): owner can export their business's data as JSON/CSV; deletion on tenant
  closure purges objects and rows after the retention window.

---

## 11. Dependency and supply-chain hygiene

- Lockfiles committed (`uv.lock`, `package-lock.json`); CI installs with `--frozen`.
- `pip-audit` and `npm audit --production` in CI; high-severity findings fail the build.
- Base images pinned by digest in prod; no `latest`.
- Minimal runtime images: API image has no ML deps, worker images have no build toolchain.
- Secrets from the environment/secret manager only; `.env.example` documents keys with dummy values.

---

## 12. Security review checklist (applied to every PR)

1. Does every new query go through a tenant-scoped repository?
2. Does the route declare a permission, and is it in the matrix in §2?
3. Is `business_id` derived from context only?
4. Are all new fields length-bounded and typed?
5. Does the response serializer strip fields the role must not see?
6. Is the write inside a transaction with the audit entry?
7. Are error paths using domain exceptions with stable codes?
8. Does the new endpoint appear in the isolation and permission tests?
9. Any new file upload — validation, size cap, storage prefix?
10. Any new external call — timeout, circuit breaker, graceful degradation?
