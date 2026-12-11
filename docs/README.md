# ShopSight AI — Design Review Packet

Phase 0 deliverable. Everything downstream (routes, tables, endpoints, week plans) is derived from
documents 01 → 10 in this folder, and implemented in the order given by `11-roadmap.md`.

`12-code-layout.md` maps the code: one package per roadmap module on the backend
(`app/modules/<module>/{routes,schemas,service,repository,models}.py`) and one folder per module on the
frontend (`src/modules/<module>/{api,schemas,hooks}.ts` + `pages/`). Read it before adding a file.

> **Status: approved 2026-12-08.** Week 0 closed; Week 1 (foundation) is built. See the root
> `README.md` for what exists, how to run it and what was verified. The items below remain the
> review list for any later amendment — changes are proposed, never silently made.

## What review means here

Approve, reject, or amend each item below. Until then, no code is written.

1. **Scope** (01 §2) — in-scope for v1 vs. deferred. Especially: is multi-currency deferred? Is
   the shelf-vision module deferred to phase 3?
2. **Tenancy model** (05 §2) — shared schema + `business_id` discriminator (chosen) vs.
   schema-per-tenant.
3. **Stock ledger model** (05 §5) — append-only movements + cached `stock_levels`.
4. **Inventory costing** (05 §5.3) — moving weighted average cost (chosen) vs. FIFO.
5. **API style** (06 §1) — REST under `/api/v1`, cursor+offset pagination, error envelope.
6. **AI gating thresholds** (08 §7) — minimum history before a forecast/anomaly is produced.
7. **Async runtime** (04 §4) — Redis + RQ vs. Celery. Chosen: RQ (simpler, Redis-only, native
   retries); Celery if you want beat schedules out of the box.
8. **Deferred-integration stubs** (11 §3) — LLM provider, object storage and email are behind
   interfaces with a local dev implementation, so the product runs with zero paid keys.

## Decisions I made and why (short form)

| Decision | Choice | Why | Alternative rejected |
|---|---|---|---|
| Tenancy | Shared schema, `business_id` on every tenant table | Cheap per tenant, one migration path, matches "many small shops" | Schema-per-tenant: migration fan-out, connection pool churn |
| Enforcement | Repository layer + `TenantContext` dependency | Covers every query path; controllers can't leak | Controller checks: forgettable |
| Money | `DECIMAL(14,2)`, `DECIMAL(14,3)` for qty | Exact arithmetic in MySQL and Python `Decimal` | Float: silent cent drift |
| Stock | Ledger + derived balance | Auditability, backdating, reconciliation | Mutable `quantity` column: unauditable |
| Auth | Argon2id + short access JWT + rotating refresh tokens | Stateless reads, revocable sessions | Long-lived JWT only: unrevocable |
| Errors | Single envelope with stable `code` | Frontend can branch on code, not prose | Ad-hoc `detail` strings |
| AI availability | Circuit-breaker + queue, degrades gracefully | "Business transactions must not fail because AI is down" | Blocking inference in request |
| Forecast model | Gradient boosting with lag features, seasonal-naive baseline | Strong tabular baseline, cheap to train, explainable | Deep sequence model first: needs more data |
| OCR posting | Draft → human confirm | OCR is wrong sometimes; a wrong purchase corrupts stock | Auto-post |

## Honest limitations of this phase

- The DDL in `05-database.md` was executed against MySQL 8 (see the note at the end of that file for
  the result). Everything else in this packet is design, not tested behaviour.
- No model has been trained. Metric targets in `08-ai-ml.md` are *targets* to be measured, not
  results.
- The 16-week plan assumes roughly one focused developer plus your own learning time.

## Sign-off

Reply with either "approved" or a list of amendments. Then I implement Week 1 (`11-roadmap.md`)
only, and stop for review at the end of each module.
