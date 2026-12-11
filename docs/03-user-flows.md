# 03 — End-to-End User Flows

Diagrams are Mermaid; they render on GitHub and in most editors. Each flow is followed by the
non-obvious decisions inside it.

---

## 1. First-run: visitor → shop with products

```mermaid
flowchart TD
    A[Landing page] --> B[Register email + password]
    B --> C{Email exists?}
    C -- yes --> C1[409 EMAIL_ALREADY_REGISTERED<br/>generic message]
    C1 --> B
    C -- no --> D[Tokens issued<br/>user has zero businesses]
    D --> E[Onboarding wizard 1/3<br/>shop name, currency, timezone]
    E --> F[POST /businesses<br/>business + owner membership<br/>+ default settings + expense categories<br/>in one transaction]
    F --> G{Add first products?}
    G -- manual --> H[Quick add: name, price, unit]
    G -- CSV --> I[Dry-run → per-row report → commit]
    G -- skip --> J[Empty dashboard with guidance]
    H --> K[Dashboard]
    I --> K
    J --> K
    K --> L{First sale?}
    L -- yes --> M[New sale screen<br/>stock now moving]
    L -- later --> K
```

**Decision:** the wizard is skippable at every step, and the dashboard is always reachable. A flow
that traps the user in setup is the most common reason small-business onboarding is abandoned.

**Decision:** "zero businesses" is a legal state. The app shell detects it and routes to onboarding
rather than showing an empty dashboard with a broken tenant header.

---

## 2. Login, session refresh, and logout

```mermaid
sequenceDiagram
    participant U as User (browser)
    participant FE as React app
    participant API as FastAPI
    participant DB as MySQL

    U->>FE: email + password
    FE->>API: POST /api/v1/auth/login
    API->>DB: SELECT user by lower(email)
    API->>API: argon2 verify (constant-time path even if user missing)
    API->>DB: INSERT refresh_tokens (family_id, hashed token)
    API-->>FE: 200 {access_token (15m), refresh_token (7d, HttpOnly cookie or body)}
    FE->>FE: keep access token in memory only

    Note over FE,API: 14 minutes later
    FE->>API: GET /api/v1/products  (Bearer expired)
    API-->>FE: 401 TOKEN_EXPIRED
    FE->>API: POST /api/v1/auth/refresh (single flight, queued callers wait)
    API->>DB: rotate: mark old token used_at, insert new token
    API-->>FE: 200 {access_token, refresh_token}
    FE->>API: retry GET /api/v1/products
    API-->>FE: 200

    Note over FE,API: attacker replays an already-used refresh token
    API->>DB: detect used_at != null → revoke whole family
    API-->>FE: 401 REFRESH_REUSE_DETECTED
    FE->>U: "Session ended for security. Sign in again."
```

**Decision:** exactly **one** in-flight refresh at a time, with other 401s parked on a queue. Naive
implementations fire N refreshes for N parallel queries, trip reuse detection, and log the user out.

**Decision:** the access token lives in memory (XSS blast radius is one page lifetime). The refresh
token is a `HttpOnly; Secure; SameSite=Lax` cookie on the API domain, with CSRF protection on the
refresh endpoint via a double-submit token.

---

## 3. Daily sale (the hot path)

```mermaid
flowchart TD
    A[Counter: New Sale] --> B[Scan barcode / type name]
    B --> C[GET /products?q=...&limit=8<br/>debounced 250ms, cached 30s]
    C --> D[Add line: qty stepper<br/>price prefilled, editable if allowed]
    D --> E{More items?}
    E -- yes --> B
    E -- no --> F[Totals computed client-side for display only]
    F --> G[POST /sales with Idempotency-Key]
    G --> H{Validate}
    H -- bad --> H1[422 field errors inline<br/>cart preserved]
    H -- stock short --> H2[409 INSUFFICIENT_STOCK<br/>highlight offending line]
    H -- ok --> I[BEGIN]
    I --> J[Lock counter row<br/>allocate invoice_no]
    J --> K[Insert sale + sale_items<br/>unit_cost_snapshot from stock_levels.avg_cost]
    K --> L[For each line: SELECT balance FOR UPDATE<br/>insert movement, update balance]
    L --> M[Insert audit_log]
    M --> N[COMMIT]
    N --> O[201 sale + authoritative totals]
    O --> P[Toast: invoice #, print/receipt, Undo 10s]
    H1 --> G
    H2 --> G
```

**Decision:** the client may compute totals for responsiveness, but the response is authoritative and
the UI reconciles visibly. Silent reconciliation is how "the total didn't match" bugs become
unresolvable support tickets.

**Decision:** the Undo affordance calls the *void* endpoint (with reason `mistake`), not a delete. It
is a 10-second window in the UI; there is no time limit on the API, which is a manager/owner action.

**Decision:** row lock order is fixed (products ascending by id) to make deadlocks between two
concurrent multi-line sales impossible rather than merely unlikely.

---

## 4. Purchase receiving (with moving-average cost)

```mermaid
sequenceDiagram
    participant M as Manager
    participant FE as UI
    participant API as FastAPI
    participant DB as MySQL

    M->>FE: Supplier, invoice no, lines (qty, unit cost)
    FE->>API: POST /purchases  {status: "received"}
    API->>API: authorize (owner|manager)
    API->>DB: BEGIN
    API->>DB: lock business_settings row (purchase counter)
    API->>DB: INSERT purchases + purchase_items
    loop each line, products ordered by id
        API->>DB: SELECT stock_levels FOR UPDATE
        API->>DB: new_avg = (on_hand*avg + qty*unit_cost) / (on_hand+qty)
        API->>DB: UPDATE stock_levels (qty +, avg_cost = new_avg)
        API->>DB: INSERT stock_movements (purchase, +qty, unit_cost)
    end
    API->>DB: INSERT audit_log
    API->>DB: COMMIT
    API-->>FE: 201 {purchase, updated_costs}
    FE-->>M: "Stock updated. 3 products' cost changed."
```

**Decision:** the receipt is the unit of truth, not the order. A `draft` purchase moves no stock, so
an owner can prepare an order and confirm when the truck actually arrives.

**Decision:** moving average is chosen over FIFO. Justification in doc 05 §5.3: shops think in "what
did I pay on average", FIFO adds layer bookkeeping with no decision value at this scale, and FIFO
backfills on an old invoice rewrite history in a way owners find surprising.

---

## 5. Invoice upload → OCR → verified purchase

```mermaid
flowchart LR
    A[Upload PDF/JPG/PNG] --> B{Validate<br/>magic bytes, size, page count}
    B -- reject --> B1[415 / 413 with reason]
    B -- ok --> C[Store in object storage<br/>key: biz/{id}/invoices/{uuid}.pdf]
    C --> D[INSERT invoice_documents status=queued]
    D --> E[Enqueue job]
    E --> F[Worker: status=processing]
    F --> G[OCR → text + layout]
    G --> H[LLM/parser → structured JSON<br/>per-field confidence]
    H --> I{Confidence gate}
    I -- all high --> J[status=needs_review]
    I -- low fields --> J2[status=needs_review<br/>+ flagged fields]
    I -- unparseable --> K[status=failed + reason]
    J --> L[Review UI: document | fields side by side]
    J2 --> L
    L --> M[User corrects, maps products]
    M --> N{Confirm}
    N --> O[Create DRAFT purchase<br/>from invoice_documents]
    O --> P[User posts purchase → stock moves]
    K --> Q[Retry or manual entry]
    P --> R[Remember supplier mapping]
```

**Decision:** OCR output never becomes stock movement directly. The chain
`document → confirmed draft → posted purchase` gives two human checkpoints and keeps the ledger
provably human-sourced.

**Decision:** the document is stored under a per-business prefix with a random object key, served via
short-lived presigned URLs. Files are never served by the API from a filesystem path derived from user
input.

---

## 6. AI forecast generation (async) and consumption

```mermaid
sequenceDiagram
    participant O as Owner
    participant FE as UI
    participant API as FastAPI
    participant Q as Redis queue
    participant W as ML worker
    participant DB as MySQL
    participant ML as MLflow

    O->>FE: Open Forecasts
    FE->>API: GET /ai/forecasts/products?horizon=7
    API->>DB: latest successful run for business + horizon
    alt fresh (< 24h)
        API-->>FE: 200 rows + run metadata
    else stale or none
        API->>DB: INSERT forecast_runs status=queued (dedupe by business+horizon)
        API->>Q: enqueue job
        API-->>FE: 202 {run_id, status:"queued", previous_run}
        FE->>FE: poll GET /ai/forecast-runs/{id} (backoff 2s→10s)
        W->>DB: load sales history (aggregated by day/product)
        W->>W: gate check → feature build → model → backtest metrics
        W->>ML: log params, metrics, artifact
        W->>DB: INSERT forecast_points, UPDATE run status=succeeded
        FE->>API: GET run → 200 rows
    end
    FE->>O: Table + accuracy badge + "not enough data" list
```

**Decision:** the endpoint is idempotent per (business, horizon, day). Pressing "refresh" ten times
enqueues one job.

**Decision:** consumers always read the *last successful* run. A failed run never blanks the UI; it
adds a warning banner with the failure reason.

---

## 7. Anomaly detection to alert

```mermaid
flowchart TD
    A[Scheduled job nightly 02:00 local] --> B[For each active business]
    B --> C{days of data >= 14?}
    C -- no --> C1[mark learning, no alerts]
    C -- yes --> D[Build daily features:<br/>revenue, expense, gross margin, txn count, discount rate]
    D --> E[Robust z-score on median/MAD per metric]
    E --> F[IsolationForest on multivariate daily vector]
    F --> G{severity}
    G -- critical/warn --> H[UPSERT anomaly_alerts<br/>unique business,entity,day,type]
    H --> I[Notification to owners/managers]
    G -- info --> J[Store silently, visible in history]
    I --> K[Owner opens alert → sees numbers + source records → ack]
```

**Decision:** dedupe key `(business_id, entity_type, entity_id, day, type)` with an upsert means a
job re-run cannot spam the bell.

**Decision:** the explanation is composed from the *statistics that fired*, not generated by an LLM.
A hallucinated explanation attached to a real alert destroys trust faster than no explanation.

---

## 8. Assistant question, grounded

```mermaid
sequenceDiagram
    participant U as Owner
    participant FE as UI
    participant API as FastAPI
    participant AST as Assistant service
    participant LLM as LLM provider
    participant DB as MySQL

    U->>FE: "What should I reorder for next week?"
    FE->>API: POST /ai/assistant/messages {conversation_id, content}
    API->>AST: authorize + rate limit (per user, per business)
    AST->>DB: load conversation (must belong to user+business)
    AST->>LLM: system prompt + tool definitions + user turn
    LLM-->>AST: tool_call: get_reorder_suggestions(horizon=7)
    AST->>AST: validate tool args against schema, clamp to allowed values
    AST->>DB: run SCOPED analytics (business_id from context, never from args)
    DB-->>AST: rows
    AST->>LLM: tool result
    LLM-->>AST: final answer with numbers
    AST->>DB: persist messages + tool trace (redacted)
    AST-->>FE: 200 {answer, citations:[{tool,period}], used_context}
    FE-->>U: Answer + "based on: reorder_suggestions, 1–7 Dec" + action button
```

**Security invariant:** `business_id` is **never** a tool parameter the model can choose. It comes from
the authenticated request context and is injected server-side. This is the single most important
design decision in the assistant module.

**Decision:** if the LLM is unreachable, return `503 AI_UNAVAILABLE`; the UI degrades to the
deterministic analytics screens, which are the same data the tool would have used.

---

## 9. Tenant switch (multi-shop owner)

```mermaid
flowchart LR
    A[Header: switch shop] --> B[GET /me/businesses]
    B --> C[Select business B]
    C --> D[POST /auth/switch-business<br/>verify membership, reissue access token<br/>with business_id + role claims]
    D --> E[Clear TanStack Query cache]
    E --> F[Navigate /b/{slug}/dashboard]
    F --> G[Every request path includes business slug<br/>server re-verifies membership]
```

**Decision:** the business is in the URL, so a link is shareable within a team and the browser back
button behaves. A purely session-stored "active business" breaks both.

**Decision:** even though the token carries `business_id`, the server re-checks membership on every
request. The claim is a convenience for logging, not an authorization source of truth.

---

## 10. Failure and degradation states

```mermaid
flowchart TD
    A[Request] --> B{Network?}
    B -- offline --> B1[Offline banner<br/>forms retain values<br/>retry button]
    B -- timeout --> B2[Backoff retry x2 then error card<br/>request_id shown]
    B -- ok --> C{Status}
    C -- 401 --> C1[Refresh once → retry → else login]
    C -- 403 --> C2[Permission page<br/>no data rendered]
    C -- 404 --> C3[Not found page<br/>with back to list]
    C -- 409 --> C4[Domain conflict<br/>inline field message + how to fix]
    C -- 422 --> C5[Field-level errors<br/>from error.details]
    C -- 429 --> C6[Slow down notice + Retry-After countdown]
    C -- 5xx --> C7[Error card with request_id + retry<br/>never stack trace]
```

Each of these is a required visual state in the frontend contract (doc 07 §5).
