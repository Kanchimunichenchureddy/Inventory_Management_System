# 12 — Code Layout: One Folder per Module

This document is the map. If you can answer "which module does this belong to?" you can find the file
in under five seconds, because **every module has the same shape**.

The organising rule is *feature first, layer second*: `sales/` contains the sales routes, its
validation, its tables, its SQL and its business rules — not one line spread across five global
folders. A module is a vertical slice you can read top to bottom, and delete in one directory if it is
ever cut.

---

## 1. Backend

```
backend/
  app/
    main.py                     # app factory: logging, middleware, routers, lifespan
    api/                        # HTTP plumbing shared by every module
      router.py                 # the API table of contents (probes + /api/v1 modules)
      deps.py                   # RequestContext, UnitOfWork dependencies
      errors.py                 # every exception → the error envelope
      middleware/request_id.py  # request id + access log
    core/                       # shared primitives, no business logic
      config.py                 # Settings (env vars, fail-fast validation)
      errors.py                 # DomainError hierarchy + ErrorCode catalogue
      logging.py                # structlog + secret redaction
      tenancy.py                # TenantContext, RequestContext
    db/                         # database plumbing shared by every module
      base.py                   # declarative Base, naming convention, mixins
      session.py                # engine, session factory, ping
      unit_of_work.py           # transaction boundary
      tenant_repository.py      # tenant-isolation chokepoint
      registry.py               # imports every module's models.py for Alembic
    modules/                    # ← one folder per roadmap module
      system/                   # week 1: /health, /ready
        routes.py
        schemas.py
        service.py
      devtools/                 # week 1: dev-only error simulation (local/test only)
        routes.py
        schemas.py
      auth/                     # week 2
        routes.py  schemas.py  models.py  repository.py  service.py
      businesses/               # week 3
      catalog/                  # week 4: categories + products
      inventory/                # week 5: ledger + levels
      sales/                    # week 6
      purchases/                # week 7: suppliers + purchases
      expenses/                 # week 8
      analytics/                # week 9
      jobs/                     # week 10: queues, job_runs, audit
      forecasting/              # week 11
      anomalies/                # week 12
      invoices/                 # week 13: upload + OCR review
      assistant/                # week 14
      admin/                    # week 15: platform admin
  migrations/                   # Alembic env + versions
  tests/
    unit/core/   unit/db/       # mirror the package being tested
    integration/                # HTTP contract, cross-module flows
    architecture/               # import boundaries, enforced statically
```

### 1.1 What each file in a module is for

| File | Contains | May import | Must not import |
|---|---|---|---|
| `routes.py` | FastAPI endpoints: path/query/body, status codes, response model | `fastapi`, own `schemas`/`service`/`dependencies`, `app.api.deps`, `app.core` | `sqlalchemy`, own `repository`/`models`, `app.db` |
| `schemas.py` | Pydantic models for every request and response of this module | `pydantic`, `app.core` | `fastapi`, `sqlalchemy`, ORM models, `app.db` |
| `service.py` | Business rules, permission checks, transaction orchestration, audit calls | own `repository`/`models`/`schemas`, `app.core`, `app.db` | `fastapi`, `starlette`, `app.api` |
| `repository.py` | Every SQL statement this module issues | `sqlalchemy`, own `models`, `app.db` | `fastapi`, own `service`/`routes` |
| `models.py` | SQLAlchemy tables for this module | `sqlalchemy`, `app.db.base` | `fastapi`, `app.db.session`, any other module |
| `dependencies.py` | Optional: module-specific `Depends` factories (e.g. `get_product_service`) | `fastapi`, own service/repository | — |

Create only the files the module needs. `system` has no tables, so it has no `models.py` or
`repository.py`; an empty file claims work that does not exist.

### 1.2 The request path, in file names

```
POST /api/v1/products
  → app/api/middleware/request_id.py     assigns request id, opens the log line
  → app/api/deps.py                      RequestContext + UnitOfWork (one transaction)
  → app/modules/catalog/routes.py        validates ProductCreate, calls the service
  → app/modules/catalog/service.py       rules: SKU unique, price ≥ cost, audit
  → app/modules/catalog/repository.py    SQL, always tenant-scoped
  → app/modules/catalog/models.py        Product table
  → app/api/errors.py                    any DomainError → {error:{code,message,request_id}}
```

Errors are raised as domain exceptions in `service.py` and rendered once, in `api/errors.py`. No
`HTTPException` in business code: the same service is callable from an RQ worker or a CLI command.

### 1.3 Adding a module (the checklist)

1. `mkdir app/modules/<module>` with `routes.py` + `schemas.py` (+ `service.py` when there is logic).
2. Mount it with two lines in `app/api/router.py`.
3. Put tables in `models.py`; add an import line to `app/db/registry.py`; `alembic revision --autogenerate`.
4. Add the permission constant and the route's `require_permission(...)`.
5. Tests: `tests/unit/<module>/` for rules, one integration test per error code, cross-tenant coverage.
6. Frontend: `src/modules/<module>/` (§2) and one route entry in `src/app/router.tsx`.
7. Update `docs/06-api-spec.md`'s endpoint table if the route is new.

### 1.4 Rules, and who enforces them

| Rule | Enforced by |
|---|---|
| Layer/file imports above | `tests/architecture/test_import_boundaries.py` (static `ast` check, runs in CI) |
| Modules never import each other | Same test — share through `core`/`db`/`api`, or call a service |
| Routes never build SQL | Same test (`routes.py` may not import `sqlalchemy` or its repository) |
| `ml/` never imports the web layer | Same test — keeps torch out of the API process |
| Tenant predicate on every query | `TenantRepository` refuses to construct without a `TenantContext` |
| One transaction per request | `UnitOfWork` dependency; routers never commit |

Conventions that a linter cannot see are written here so review can catch them: services do not
return ORM objects that the router then serialises with lazy relationships (use explicit `selectinload`
or a schema built inside the service); money is `Decimal`, never `float`; timestamps are UTC.

---

## 2. Frontend

```
frontend/src/
  app/                          # composition only
    App.tsx                     # providers + router
    router.tsx                  # the route table (single source of truth)
    providers.tsx               # QueryClient, ErrorBoundary (Auth/Toast in week 2)
    layouts/AppShell.tsx        # sidebar + topbar + <Outlet/>
  components/ui/                # design system primitives (Button, Card, Badge, …)
  lib/                          # framework-free shared code
    api/client.ts               # fetch wrapper: envelope parsing, refresh, retries
    api/errors.ts               # ApiError, describeError
    api/queryKeys.ts            # typed query key factory
    queryDefaults.ts  cn.ts
  modules/                      # ← mirrors the backend module names
    system/
      api.ts                    # HTTP calls for this module
      schemas.ts                # Zod response contracts (types inferred from them)
      hooks.ts                  # TanStack Query hooks
      components/               # module-only components (optional)
      pages/                    # route-level screens (composed by app/router.tsx)
        FoundationPage.tsx
        NotFoundPage.tsx
    auth/                       # week 2: api.ts schemas.ts hooks.ts pages/ components/
    products/  inventory/  sales/  purchases/  expenses/
    analytics/  ai/  invoices/  notifications/  settings/  admin/
  styles/index.css
  test/setup.ts
```

### 2.1 Why modules instead of `pages/` + `features/`

`pages/sales/…` and `features/sales/…` split one feature across two top-level trees, so "open the
sales code" means opening two folders and remembering which half is which. `modules/sales/` holds the
page, its hooks, its schemas and its components together; the only file outside the module is the
route entry that points at it.

| Question | Answer |
|---|---|
| Where is the sales list screen? | `src/modules/sales/pages/SalesListPage.tsx` |
| Where is the request that creates a sale? | `src/modules/sales/api.ts` |
| What does the API return for a sale? | `src/modules/sales/schemas.ts` |
| Where is the query that caches sales? | `src/modules/sales/hooks.ts` |
| Where is it wired into a URL? | `src/app/router.tsx` |

### 2.2 Rules

- `modules/*/pages/*` may be imported **only** by `src/app/router.tsx` (or an `app/` layout). ESLint
  `no-restricted-imports` enforces it; the route table stays the single source of truth.
- A module imports another module's `api`/`hooks`/`schemas` only through an explicit, documented
  dependency (e.g. `sales` uses `products`' search hook). It never imports another module's `pages`.
- Cross-module visual components belong in `components/ui`, not copy-pasted.
- Server state lives in TanStack Query; URL state in `useSearchParams`; never a global store.
- Every module's `schemas.ts` is the boundary: responses are parsed, not cast.

---

## 3. Where does a new file go?

| The file is… | Backend | Frontend |
|---|---|---|
| An endpoint for sales | `app/modules/sales/routes.py` | — |
| A validation rule for a product's price | `app/modules/catalog/schemas.py` | `src/modules/products/schemas.ts` |
| A business rule ("cannot void twice") | `app/modules/sales/service.py` | — |
| A SQL query with a tenant filter | `app/modules/sales/repository.py` | — |
| A table definition | `app/modules/sales/models.py` | — |
| A `Depends()` factory for a module | `app/modules/<module>/dependencies.py` | — |
| A shared date/money helper | `app/core/` | `src/lib/` |
| A button | — | `src/components/ui/Button.tsx` |
| A page | — | `src/modules/<module>/pages/` |
| An RQ job | `app/modules/<module>/jobs.py` | — |
| A CLI command | `app/cli/` (week 10) | — |
