# 07 — Frontend Architecture, Routes & File Structure

---

## 1. Route map

Public routes have no app shell. `/b/:slug/*` is the tenant scope — the slug is in the URL so links are
shareable and the back button works (doc 03 §9).

| Path | Page | Access | Data |
|---|---|---|---|
| `/` | Marketing/landing | public | static |
| `/login` | Login | public | `useLogin` |
| `/register` | Register | public | `useRegister` |
| `/forgot-password` | Request reset | public | `useForgot` |
| `/reset-password?token=` | Set new password | public | `useReset` |
| `/invite/:token` | Invitation accept/preview | public + session | `useInvitation` |
| `/onboarding/business` | Create first business | authenticated, 0 businesses | `useCreateBusiness` |
| `/onboarding/products` | Add first products (skippable) | authenticated + 1 business | import/manual |
| `/b/:slug/dashboard` | Dashboard | any member | summary, trend, low stock, alerts |
| `/b/:slug/sales` | Sales list | `sale:read` | paginated sales |
| `/b/:slug/sales/new` | New sale (counter UI) | `sale:write` | product search |
| `/b/:slug/sales/:publicId` | Sale detail | `sale:read` | sale + items + void |
| `/b/:slug/products` | Products table | `product:read` | products, filters |
| `/b/:slug/products/new` | Create product | `product:write` | categories |
| `/b/:slug/products/:publicId` | Product detail + stock ledger | `product:read` | product, movements |
| `/b/:slug/inventory` | Stock levels, low stock | `inventory:read` | levels |
| `/b/:slug/inventory/adjust` | Adjustment form | `inventory:write` | products |
| `/b/:slug/purchases` | Purchases list | `purchase:read` | paginated |
| `/b/:slug/purchases/new` | New purchase | `purchase:write` | suppliers, products |
| `/b/:slug/purchases/:publicId` | Purchase detail / receive | `purchase:read` | purchase |
| `/b/:slug/suppliers` | Suppliers | `supplier:read` | list |
| `/b/:slug/customers` | Customers | `customer:read` | list |
| `/b/:slug/expenses` | Expenses | `expense:read` | list, monthly total |
| `/b/:slug/expenses/new` | Add expense | `expense:write` | categories |
| `/b/:slug/analytics` | Analytics (products, categories, P&L) | `analytics:read` | charts |
| `/b/:slug/ai/forecasts` | Demand forecasts | `ai:read` | run, items, accuracy |
| `/b/:slug/ai/alerts` | Anomaly alerts | `ai:read` | alerts |
| `/b/:slug/ai/assistant` | Business assistant | `ai:assistant` | conversation |
| `/b/:slug/ai/vision` | Shelf scan (experimental) | `ai:write` | scans |
| `/b/:slug/invoices` | Invoice list | `invoice:read` | documents |
| `/b/:slug/invoices/upload` | Upload invoice | `invoice:write` | – |
| `/b/:slug/invoices/:publicId` | Review & confirm | `invoice:read` | document |
| `/b/:slug/notifications` | Notification centre | any member | notifications |
| `/b/:slug/settings` | Business settings | `business:write` | settings |
| `/b/:slug/settings/members` | Team & invitations | `member:read` | members |
| `/b/:slug/settings/audit` | Audit log | `audit:read` | audit |
| `/b/:slug/settings/profile` | My profile | any member | me |
| `/admin` | Platform overview | platform admin | metrics |
| `/admin/businesses` | Tenant list | platform admin | businesses |
| `/admin/businesses/:id` | Tenant detail | platform admin | tenant health |
| `/admin/jobs` | Job queue | platform admin | job runs |
| `/admin/models` | Model registry | platform admin | models |
| `*` | Not found | – | – |

Guards, in order: `RequireAuth` → `RequireBusiness` (membership from `/me/businesses`; 404 page if not)
→ `RequirePermission` (renders the permission-denied page, never a blank screen).

### 1.1 Navigation by role

| Nav item | Owner | Manager | Staff |
|---|---|---|---|
| Dashboard | ✓ | ✓ | ✓ (no profit card) |
| New Sale / Sales | ✓ | ✓ | ✓ |
| Products / Inventory | ✓ | ✓ | ✓ (no cost price) |
| Purchases / Suppliers | ✓ | ✓ | – |
| Customers | ✓ | ✓ | ✓ |
| Expenses | ✓ | ✓ | – |
| Analytics | ✓ | ✓ | – |
| AI (forecasts, alerts, assistant) | ✓ | ✓ | – |
| Invoices | ✓ | ✓ | – |
| Settings (business, members, audit) | ✓ | business/profile only | profile only |

Nav is derived from a single `permissionsFor(role)` function — the same source as the route guards, so
a nav item and its route can never disagree.

---

## 2. File structure

```
frontend/
  src/
    app/
      App.tsx                 # providers + router
      router.tsx              # route table (single source of truth)
      providers.tsx           # QueryClient, Auth, Toast, ErrorBoundary
      layouts/
        AppShell.tsx          # sidebar + topbar + outlet
        AuthLayout.tsx
        SettingsLayout.tsx
    modules/                  # one folder per module — mirrors app/modules/
      system/                 # week 1: probes + app-level pages
        api.ts schemas.ts hooks.ts
        pages/{FoundationPage,NotFoundPage,PermissionDeniedPage,OfflinePage}.tsx
      auth/                   # week 2: api.ts schemas.ts hooks.ts pages/{Login,Register,Forgot,Reset}.tsx
      onboarding/             # week 3
      dashboard/              # week 8
      products/               # week 4: api.ts schemas.ts hooks.ts components/ pages/
      inventory/              # week 5
      sales/                  # week 6
      purchases/              # week 7 (suppliers live here)
      expenses/               # week 8
      analytics/              # week 9
      ai/                     # weeks 11–12, 14: forecasts, alerts, assistant, vision
      invoices/               # week 13
      notifications/          # week 10
      settings/               # week 3: business, members, audit, profile
      admin/                  # week 15
    components/
      ui/                     # design system primitives
        Button.tsx Input.tsx Select.tsx Textarea.tsx Checkbox.tsx
        Modal.tsx Drawer.tsx Table.tsx Pagination.tsx Tabs.tsx Badge.tsx
        Card.tsx KpiCard.tsx EmptyState.tsx ErrorState.tsx Skeleton.tsx
        Toast.tsx Tooltip.tsx ConfirmDialog.tsx FileDropzone.tsx MoneyInput.tsx
        QuantityInput.tsx DateRangePicker.tsx PermissionGate.tsx
      charts/
        RevenueTrendChart.tsx CategoryMixChart.tsx TopProductsChart.tsx
        ForecastChart.tsx HeatmapChart.tsx   # thin Recharts wrappers, shared theming
      layout/
        Sidebar.tsx Topbar.tsx BusinessSwitcher.tsx NotificationBell.tsx
        MobileNav.tsx PageHeader.tsx
    lib/
      api/
        client.ts             # fetch wrapper: auth, retry, error mapping, idempotency
        errors.ts             # ApiError + code→message mapping
        queryKeys.ts          # typed query key factory (cache invalidation discipline)
        schema.d.ts           # generated from OpenAPI
      money.ts                # Decimal-ish formatting/parsing (string in, string out)
      dates.ts                # business-timezone helpers
      permissions.ts          # permissionsFor(role), single source of truth
      format.ts cn.ts
    hooks/                    # shared only; module-specific hooks live in the module
      useDebounce.ts usePagination.ts useMediaQuery.ts useIdempotencyKey.ts
      useOnlineStatus.ts useBusinessSlug.ts useToast.ts
    styles/index.css          # tailwind layers + design tokens
  tests/
    components/  # Vitest + Testing Library
    fixtures/
  e2e/           # Playwright specs, one file per workflow
  vite.config.ts tailwind.config.ts tsconfig.json
```

**Rule:** a module's `pages/` are composed only by `src/app/router.tsx`. One module may use another
module's `api`/`hooks`/`schemas`, never its pages. Shared visuals live in `components/`, shared
logic in `lib/`. Enforced by an ESLint `no-restricted-imports` rule, because the alternative is a
dependency graph nobody can untangle at week 12.

See `docs/12-code-layout.md` §2 for the module file roles (`api.ts`, `schemas.ts`, `hooks.ts`,
`components/`, `pages/`) and the reasoning behind the change from the earlier `pages/` + `features/`
split.

---

## 3. State ownership

| State | Owner | Tool |
|---|---|---|
| Server data (products, sales, forecasts…) | TanStack Query | `useQuery` with keys from `queryKeys.ts` |
| Mutations | TanStack Query | `useMutation`, targeted `invalidateQueries` |
| URL state (filters, page, date range, search) | URL | `useSearchParams` — shareable, back-button correct |
| Session (tokens, current user) | Auth context | in-memory access token + refresh cookie |
| Cart / draft forms | Component state + sessionStorage | survives accidental refresh on the counter |
| UI state (modals, tabs, sidebar) | Component state | never globalised |

No Redux. There is no cross-cutting client state that justifies it; server state is the bulk of it and
TanStack Query already solves it.

### 3.1 Query key discipline

```ts
export const qk = {
  products: {
    all: (b: string) => ['products', b] as const,
    list: (b: string, f: ProductFilters) => ['products', b, 'list', f] as const,
    detail: (b: string, id: string) => ['products', b, 'detail', id] as const,
  },
  sales: { /* … */ },
};
```

Invalidation is explicit and narrow: creating a sale invalidates `sales.list`, `inventory.levels`, and
`dashboard.summary` — not the whole cache. Blanket invalidation is why dashboards feel slow.

---

## 4. Page state contract (mandatory for every page)

Every page implements all seven states. A page missing one fails review.

| State | UI |
|---|---|
| Loading | Skeletons matching the final layout (not a centred spinner) |
| Empty | Illustration + one primary action + one sentence of guidance |
| Success | Data, plus a clear indication of the period/scope it covers |
| Error (server) | `ErrorState` with human message + `request_id` + retry |
| Validation | Inline, per field, from `error.details[].field`, focus moves to first error |
| Permission denied | `PermissionDeniedPage` explaining which role is needed and who to ask |
| Network/offline | Persistent banner, retry, form values preserved, submit disabled |

Plus asynchronous-AI states where relevant: `queued`, `processing` (with progress), `stale`
(showing last run + timestamp), `insufficient_data`, `failed` (with retry and manual fallback).

---

## 5. Forms

React Hook Form + Zod, schemas mirroring the backend's `schemas/` one-to-one (field names identical so
backend 422 details map straight onto form fields).

```ts
const saleSchema = z.object({
  sold_at: z.string(),
  payment_method: z.enum(['cash','card','upi','credit','other']),
  items: z.array(z.object({
    product_id: z.number().int().positive(),
    quantity: z.string().regex(/^\d+(\.\d{1,3})?$/),
    unit_price: moneyString,
    discount_amount: moneyString.default('0.00'),
  })).min(1, 'Add at least one item').max(100),
});
```

Money and quantity are kept as **strings** through the whole client, formatted for display with
`Intl.NumberFormat`. Parsing to `number` for arithmetic is limited to display-only subtotal previews.

---

## 6. Design system

- **Tokens** in `tailwind.config.ts`: one primary hue, one accent, semantic `success/warning/danger`,
  neutral scale, radii (4/8/12), shadows (2), spacing on a 4px grid.
- **Type scale:** 14/16/18/20/24/30 with 16px base; body line-height 1.5. Owners are often 40+ and on
  cheap phones — 12px secondary text is used sparingly and never for numbers that matter.
- **Numbers:** tabular figures (`font-variant-numeric: tabular-nums`) in all tables, right-aligned,
  same decimal places per column.
- **Colour semantics:** green = profit/positive, red = loss/critical — always paired with an icon or
  label so colour-blind users get the meaning (WCAG 1.4.1).
- **Charts:** Recharts with a shared theme; max 4 series per chart, legend always visible, tooltips
  show exact values, no 3D, no animation longer than 150 ms, no pie chart with > 6 categories
  (use a bar chart instead).
- **Tables** on mobile: horizontal scroll with a sticky first column, not card-per-row (shops scan
  columns).
- **Density:** the counter screen (New Sale) uses a larger hit target (min 44×44 px) and full keyboard
  flow.

---

## 7. Accessibility & responsiveness

- WCAG 2.1 AA: contrast ≥ 4.5:1 for text, focus rings always visible, no keyboard traps in modals,
  `aria-live="polite"` for toasts, labels tied to inputs, error text linked via `aria-describedby`.
- Every interactive element reachable and operable by keyboard; skip-to-content link in the shell.
- Breakpoints: ≥ 1280 desktop (sidebar + content), 768–1279 tablet (collapsible sidebar),
  < 768 phone (bottom nav for the 5 top actions, drawer for the rest). Minimum 360 px.
- `prefers-reduced-motion` honoured globally.

---

## 8. Error handling in the client

`lib/api/client.ts` responsibilities, in order:

1. Attach `Authorization`, `X-Business`, `X-Request-Id` (uuid), and `Idempotency-Key` on mutations.
2. On `401 TOKEN_EXPIRED`: single-flight refresh, queue other requests, retry once.
3. On `401` after refresh: clear session, redirect to `/login?next=…`.
4. On `429`: surface `Retry-After` countdown, do not auto-retry.
5. On `5xx`/network: retry GETs at most twice with backoff; never retry mutations.
6. Map the envelope to `ApiError { code, message, details, requestId, status }`; components switch on
   `code`, never on `message` (messages change, codes don't).
7. Report unexpected errors to the error boundary with the `request_id` shown to the user.

Global `ErrorBoundary` renders a recoverable panel (reload / go to dashboard) rather than a white
screen, and never shows a stack trace in production.
