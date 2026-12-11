# 04 — System Architecture & Communication Design

---

## 1. Topology

```mermaid
flowchart TB
    subgraph Client
        B[Browser<br/>React + Vite SPA]
    end

    subgraph Edge
        RP[Reverse proxy / TLS<br/>nginx in dev, platform LB in prod]
    end

    subgraph App["Application tier"]
        API[FastAPI app<br/>uvicorn workers]
        WK[Worker processes<br/>RQ: ai, ocr, notify]
    end

    subgraph Data["Stateful tier"]
        DB[(MySQL 8<br/>primary)]
        RD[(Redis 7<br/>cache, queues, rate limits)]
        OBJ[(Object storage<br/>MinIO dev / S3 prod)]
    end

    subgraph Ext["Optional external"]
        LLM[LLM provider]
        SMTP[Email]
        MLF[MLflow tracking]
    end

    B -->|HTTPS /api/v1| RP --> API
    API -->|SQL| DB
    API -->|cache, counters, enqueue| RD
    API -->|presign, metadata| OBJ
    WK -->|SQL| DB
    WK -->|dequeue| RD
    WK -->|read/write files| OBJ
    WK -->|train/infer metadata| MLF
    API -.->|assistant calls| LLM
    WK -.->|OCR extraction| LLM
    WK -.->|invites, alerts| SMTP
```

**Why one codebase, two processes.** The API and the workers share models, schemas, repositories and
services — forking them into separate repos in week 1 costs you a shared-library release cycle for
zero benefit at this scale. What they must *not* share is a runtime: heavy ML imports (torch, cv2)
never load in the API process, because an API pod that imports torch pays ~1.5s on cold start and
several hundred MB of RSS for nothing.

**Rule:** the web layer (`app/api`, and every module's `routes.py`) never imports `app.ml`, `torch`,
`cv2`, or `ultralytics`. Enforced by an import test (`tests/architecture/test_import_boundaries.py`).

---

## 2. Request lifecycle (and the layer contract)

```
HTTP → Router (path/query/body schema)
     → Dependencies: RequestContext (request_id, ip, user agent)
                    → Auth (decode JWT → User)
                    → Tenant (resolve business by slug → membership → TenantContext)
                    → Permission (role → required permission)
     → Service (business rules, transaction boundary, audit)
     → Repository (all SQL; always tenant-scoped)
     → MySQL
     ← Pydantic response model
```

Concrete dependency chain in code shape:

```python
# app/modules/catalog/routes.py — the module that owns products
@router.post("", response_model=ProductRead, status_code=201)
async def create_product(
    payload: ProductCreate,
    ctx: TenantContext = Depends(require_permission(Permission.PRODUCT_WRITE)),
    svc: ProductService = Depends(get_product_service),
) -> ProductRead:
    return await svc.create(ctx, payload)
```

- `TenantContext` is a frozen dataclass: `business_id`, `user_id`, `role`, `request_id`, `permissions`.
  It is the *only* place `business_id` comes from. No service method accepts a bare `business_id`
  argument from the router.
- Services raise **domain exceptions** (`ProductSkuTaken`, `InsufficientStock`), never `HTTPException`.
  A middleware maps domain exceptions → error envelope. This keeps services usable from workers and CLI.
- Repositories are the only layer that builds SQL. `TenantRepository` injects `business_id` into every
  query and refuses to operate without a context (fails loudly at construction, not silently at query).

### 2.1 Transaction boundary

One service call = one transaction, opened by a `UnitOfWork` dependency:

```python
async with uow.begin():                 # session per request, committed on success
    sale = await sales_repo.create(ctx, data)
    await inventory_service.apply_sale(uow, ctx, sale)
    await audit.record(uow, ctx, "sale.create", sale)
```

Nested operations use savepoints. The `UnitOfWork` rolls back on any exception. Routers never commit.

### 2.2 Async vs sync

**Chosen:** SQLAlchemy 2.0 async (`aiomysql`) + `async` endpoints throughout, because a counter terminal
polling product search and a dashboard issuing eight aggregates concurrently is exactly the I/O-bound
workload async serves. Cost accepted: no lazy-loading (all relationships loaded explicitly via
`selectinload`), and ML code is sync inside workers where it belongs.

---

## 3. Layered module boundaries

The code is organised **feature first, layer second**: every roadmap module is one package under
`app/modules/<module>/`, and inside it the same file names carry the same responsibilities. Shared
plumbing lives in `app/{core,db,api}`. Full map and checklist: `docs/12-code-layout.md`.

```
app/modules/<module>/
    routes.py       HTTP in/out only
    schemas.py      input validation + response contracts
    service.py      business rules, transaction orchestration
    repository.py   all SQL, tenant-scoped
    models.py       tables
```

| File | May import | Must not import |
|---|---|---|
| `routes.py` | FastAPI, own schemas/service, `api.deps`, `core` | SQLAlchemy, own repository/models, `db` |
| `schemas.py` | Pydantic, `core` | FastAPI, SQLAlchemy, ORM models |
| `service.py` | own repository/models/schemas, `core`, `db` | FastAPI, Starlette, `api` |
| `repository.py` | SQLAlchemy, own models, `db` | FastAPI, own service/routes |
| `models.py` | SQLAlchemy, `db.base` | FastAPI, any other module |

Two rules keep the slices independent: **modules never import each other** (share through
`core`/`db`/`api`, or call a service), and **no module needs another module's ORM model** — a foreign
key is declared by table name, not by importing the class.

`app/core` is the shared kernel and imports no other app package. `app/db` is imported by modules and
never imports them back, with one documented exception: `db/registry.py` imports each module's
`models.py` so Alembic can see the whole schema.

The `ml/` boundary matters: it takes `pd.DataFrame` in and returns dataclasses out, so models can be
evaluated in a notebook or a CI job without a database.

---

## 4. Background processing

**Chosen:** RQ with Redis. Three queues with separate workers so OCR backlogs never starve alerts:

| Queue | Jobs | Worker | Retry policy |
|---|---|---|---|
| `ocr` | `extract_invoice`, `reprocess_document` | 1–2, ML deps | 3 attempts, exp backoff 30s/2m/10m, no retry on 4xx-class extraction errors |
| `ai` | `generate_forecast`, `detect_anomalies`, `train_product_model` | 1, heavy | 2 attempts; idempotent by `(business, horizon, run_date)` |
| `notify` | `send_email`, `fanout_notification` | 1 light | 5 attempts, backoff, dead-letter at the end |

```mermaid
sequenceDiagram
    participant API
    participant RD as Redis
    participant W as Worker
    participant DB as MySQL
    API->>DB: INSERT job row (status=queued) ← DB is the source of truth
    API->>RD: enqueue(job_id)
    W->>RD: dequeue
    W->>DB: UPDATE job status=processing, attempts+=1 (atomic guard)
    W->>W: work
    alt success
        W->>DB: status=succeeded, result
    else failure, attempts < max
        W->>DB: status=queued, error
        W->>RD: re-enqueue with delay
    else failure, exhausted
        W->>DB: status=failed
        W->>DB: INSERT notification (owner)
    end
```

**Decision:** the database row is the source of truth for job state; Redis is only the transport. A
flushed Redis loses throughput, not your invoices — a reconciler re-enqueues `queued` rows older than
5 minutes. This is the difference between "the queue is down" and "we lost the work".

**Decision:** no Celery beat dependency for v1; a tiny `scheduler` container with APScheduler enqueues
nightly anomaly detection per business and daily forecast runs. It is a worker, not a cron on the host.

---

## 5. Caching (Redis) — only where justified

| Key | TTL | Invalidation | Why |
|---|---|---|---|
| `dash:{biz}:{period}:{tz}` | 60 s | TTL only | Dashboard = 8 aggregates; 60 s staleness is acceptable to a shop owner |
| `prod:search:{biz}:{qhash}` | 30 s | TTL only | Counter typing must feel instant |
| `rl:{scope}:{key}` | window | TTL | Rate limiting counters |
| `idem:{biz}:{key}` | 24 h | TTL | Fast idempotency short-circuit (DB row is authoritative) |
| `session:revoked:{jti}` | ≤ access TTL | TTL | Instant logout without a DB hit per request |

**Not cached:** anything a user is about to mutate, stock balances, and anything where "stale" would
mean "wrong money". Cache is explicitly *not* a source of truth; a cache miss must always be correct.

---

## 6. File storage

- Uploads go **direct** to object storage via a presigned PUT when the file is > 2 MB; small files go
  through the API. Either way the API records `attachments` metadata (key, mime, size, sha256, uploader).
- Bucket layout: `biz/{business_id}/products/{uuid}.webp`, `biz/{business_id}/invoices/{uuid}.pdf`,
  `biz/{business_id}/receipts/{uuid}.jpg`. Tenant prefix is derived server-side from context.
- Reads are presigned GETs, 5-minute expiry, generated only after an authorization check.
- Upload validation: size cap, magic-byte sniff (`python-magic`), image re-encode through Pillow to strip
  EXIF and neutralize polyglot files, PDF page cap, and a virus-scan hook (no-op in dev).
- Local dev uses MinIO with the same S3 API, so no code path is dev-only.

---

## 7. Configuration & secrets

`app/core/config.py` — Pydantic `BaseSettings`, one `Settings` object, validated at startup
(fail fast), 12-factor env vars, `.env.example` committed, `.env` never committed.

Groups: `APP_*` (env, debug, cors origins, api prefix), `DB_*`, `REDIS_*`, `JWT_*` (secret, algs, TTLs),
`STORAGE_*`, `LLM_*` (provider, key, model, timeout, daily quota), `OCR_*`, `EMAIL_*`, `RATE_LIMIT_*`,
`ML_*` (artifact dir, mlflow uri, gates).

Rules: `JWT_SECRET` must be ≥ 32 chars or startup fails; `debug` must be false when `env=production`;
secrets are read from env only and never echoed by `/health` or error payloads.

---

## 8. Logging, observability, health

- **Structured JSON logs** via `structlog`: every record carries `timestamp`, `level`, `event`,
  `request_id`, `user_id`, `business_id`, `route`, `status`, `duration_ms`.
- **Middleware** assigns `request_id` (from `X-Request-Id` or generated), logs one line per request,
  and puts `request_id` in every error body and in the `X-Request-Id` response header.
- **Redaction filter** strips `password`, `token`, `authorization`, `secret`, `api_key` keys from logs.
- **Health:** `/health` (liveness, no dependencies) and `/ready` (DB + Redis ping, returns 503 when not
  ready). Workers expose a heartbeat row in `job_runs`, surfaced to platform admin.
- **Metrics (P1):** `/metrics` Prometheus — request duration histogram, error counter by code, queue
  depth, AI job duration/failure, forecast gate-skip count.
- **Audit** is separate from logs: durable, business-queryable, insert-only (doc 05 §9).

---

## 9. Deployment

```yaml
# docker-compose.yml (dev, and the shape of prod)
services:
  api:        # uvicorn, 2 workers, mounts ./backend
  worker-ai:  # rq worker ai (has ml deps)
  worker-ocr: # rq worker ocr (has ocr deps)
  worker-notify:
  scheduler:
  db:         # mysql:8.0, healthcheck, volume
  redis:      # redis:7-alpine, appendonly
  minio:      # object storage + console
  mailhog:    # email in dev
  frontend:   # vite dev server / nginx in prod
```

Migration flow: `alembic upgrade head` runs as an explicit release step (init container / CI stage),
never automatically inside the API container's start command — N workers racing migrations corrupt
schema history.

Prod shape: managed MySQL with PITR, managed Redis, S3, API behind a load balancer, workers scaled
independently, `structlog` JSON shipped to the platform log sink.

---

## 10. Frontend ↔ backend contract

- Single typed client (`src/lib/api/client.ts`): base URL from env, attaches `Authorization`,
  `X-Business`, `X-Request-Id`, `Idempotency-Key` (per mutation attempt).
- Every response is validated against a Zod schema at the boundary, so a backend field rename fails
  loudly in dev instead of rendering `undefined` in production.
- TanStack Query owns server state: `staleTime` 30 s for lists, 60 s for dashboard, `retry: 1` for
  queries and **0** for mutations (mutations are never silently retried — they need idempotency keys).
- Optimistic updates only for local-only state (cart, filters). Money and stock are never optimistic.
- Generated types: OpenAPI from FastAPI → `openapi-typescript` in CI → `src/lib/api/schema.d.ts`.
  Hand-written types drift; generated ones don't.

---

## 11. Cross-cutting request concerns

| Concern | Where | Notes |
|---|---|---|
| Authn | `modules/auth/service.py` + `dependencies.py` | access token → user; checks `is_active` |
| Authz | `core/permissions.py` | role→permission map (doc 09 §2) |
| Tenancy | `api/deps.py` → `TenantContext` | slug → business → membership → `TenantContext` |
| Validation | each module's `schemas.py` | strict types, `Decimal` for money, constraints in the schema |
| Idempotency | `api/middleware/idempotency.py` | required on POST /sales, /purchases, /expenses |
| Rate limit | `api/middleware/rate_limit.py` | redis token bucket, per IP and per user |
| Error mapping | `api/errors.py` | domain exception → envelope |
| Audit | `modules/jobs/service.py` (week 10) | called inside the same transaction as the change |
| Pagination | `core/pagination.py` | `?page&page_size` (default 20, max 100) + `total`; cursor for ledger |
