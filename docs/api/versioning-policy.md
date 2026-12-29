# API Versioning & Contract Policy (`/api/v1/`)

## 1. Versioning Scheme

- All REST API routes live under an explicit URI major prefix: `/api/v1/<module>/...`.
- The single source of truth for request/response contracts is [openapi.yaml](openapi.yaml), generated automatically via `drf-spectacular --validate`.
- The React frontend consumes compile-time types generated directly from `openapi.yaml` into [schema.d.ts](../../frontend/src/api/schema.d.ts) (`npm run generate:types`), eliminating hand-maintained DTO drift.

## 2. Backward-Compatible vs. Breaking Changes

Within `/api/v1/`, **only non-breaking (additive) changes are permitted**:

1. **Permitted (Non-Breaking):**
   - Adding new endpoints or optional query parameters.
   - Adding new optional fields to responses.
   - Adding new **optional** request fields with safe defaults (demonstrated in Item 3 with `SalesOrderCreateSerializer.priority`, defaulting to `"standard"` when omitted by older `/api/v1` clients, paired with expand-and-contract migrations `sales.0002` + `sales.0003`).
   - Adding enum values only where clients handle unknown/default display cleanly.

2. **Forbidden Without Major Version Bump (`/api/v2/`):**
   - Removing, renaming, or changing the type/format/nullability of an existing field.
   - Making an existing optional request parameter required.
   - Changing authentication/idempotency header semantics or HTTP status codes on success paths.

## 3. Deprecation Lifecycle

When a breaking change becomes unavoidable:
1. Introduce `/api/v2/` alongside `/api/v1/` (shared domain service layer inside each Django app ensures zero business-logic duplication).
2. Annotate `/api/v1/` responses with `Deprecation: true` and `Sunset: <RFC 7231 HTTP-date>` headers for at least one full release cycle / 90 days.
3. Monitor `/api/v1/` call volume on Prometheus (`django_http_requests_total_by_view_transport_method_total`) until traffic drains to zero before removal.

## 4. Contract Testing Strategy (Justification vs. Pact Broker)

We enforce **bidirectional OpenAPI Contract Verification** rather than operating an external Pact Broker:
- **Why OpenAPI Consumer + Provider Contract Verification instead of Pact Broker / Schemathesis:**
  - The repository owns both the Django REST provider and the single React SPA consumer inside one modular monorepo with `drf-spectacular` generating an exact OpenAPI 3.0.3 schema.
  - Using Pact Broker would add an external stateful service to CI/local dev for a single monorepo consumer, whereas `schemathesis` currently conflicts with `pytest 9.2` dependency bounds in `requirements-dev.txt`.
  - Instead, we verify **both directions natively in CI** with zero extra infrastructure:
    1. **Schema Freshness & Drift Gate (`ci.yml`):** Fails CI if `manage.py spectacular --validate` output differs from `docs/api/openapi.yaml` or `openapi-typescript` output differs from `frontend/src/api/schema.d.ts`.
    2. **Consumer Contract Suite ([frontend/contracts/consumer-contract.test.ts](../../frontend/contracts/consumer-contract.test.ts)):** Parses `docs/api/openapi.yaml` inside Vitest, scans all `frontend/src/**` API calls automatically via `collectClientEndpoints()` so **CI fails if any client endpoint lacks a consumer contract entry**, and verifies every path, HTTP method, required header (`Idempotency-Key`, `X-CSRFToken`), request body property, and response schema field exists with compatible types.
    3. **Provider Schema Conformance Suite ([backend/config/tests/test_openapi_contract.py](../../backend/config/tests/test_openapi_contract.py)):** Executes real authenticated requests across all **66** client-called endpoints and validates every JSON response payload via `jsonschema` directly against its declared OpenAPI 3 component schema.

## 5. Complete React Client Endpoint Inventory (66 Endpoints)

Every `(method, path)` pair called by `frontend/src` is covered by both the consumer contract scanner (`npm run test:contracts`) and the provider verification suite (`test_openapi_contract.py`):

| Module | Method & Path |
| --- | --- |
| **Accounts (9)** | `GET /api/v1/accounts/auth/session/`, `GET /api/v1/accounts/auth/csrf/`, `POST /api/v1/accounts/auth/login/`, `POST /api/v1/accounts/auth/refresh/`, `POST /api/v1/accounts/auth/logout/`, `GET /api/v1/accounts/me/`, `GET /api/v1/accounts/users/`, `PATCH /api/v1/accounts/users/{id}/`, `POST /api/v1/accounts/users/{id}/unlock/` |
| **Audit & Reporting (4)** | `GET /api/v1/audit/logs/`, `GET /api/v1/audit/entity-timeline/`, `GET /api/v1/reporting/dashboard/`, `GET /api/v1/reporting/search/` |
| **Inventory (6)** | `GET /api/v1/inventory/warehouses/`, `GET /api/v1/inventory/products/`, `GET /api/v1/inventory/stock/`, `GET /api/v1/inventory/transactions/`, `POST /api/v1/inventory/receipts/`, `POST /api/v1/inventory/adjustments/` |
| **Sales (9)** | `GET /api/v1/sales/customers/`, `POST /api/v1/sales/customers/`, `GET /api/v1/sales/orders/`, `POST /api/v1/sales/orders/`, `GET /api/v1/sales/orders/{id}/`, `GET /api/v1/sales/orders/{id}/lifecycle/`, `POST /api/v1/sales/orders/{id}/reserve/`, `POST /api/v1/sales/orders/{id}/dispatch/`, `POST /api/v1/sales/orders/{id}/cancel/` |
| **Procurement (11)** | `GET /api/v1/procurement/suppliers/`, `GET /api/v1/procurement/requisitions/`, `POST /api/v1/procurement/requisitions/`, `POST /api/v1/procurement/requisitions/{id}/submit/`, `POST /api/v1/procurement/requisitions/{id}/approve/`, `POST /api/v1/procurement/requisitions/{id}/reject/`, `POST /api/v1/procurement/requisitions/{id}/convert/`, `GET /api/v1/procurement/purchase-orders/`, `POST /api/v1/procurement/purchase-orders/{id}/issue/`, `POST /api/v1/procurement/purchase-orders/{id}/cancel/`, `POST /api/v1/procurement/purchase-orders/{id}/receive/` |
| **Manufacturing (9)** | `GET /api/v1/manufacturing/boms/`, `POST /api/v1/manufacturing/boms/`, `POST /api/v1/manufacturing/boms/{id}/activate/`, `GET /api/v1/manufacturing/work-orders/`, `POST /api/v1/manufacturing/work-orders/`, `POST /api/v1/manufacturing/work-orders/{id}/release/`, `POST /api/v1/manufacturing/work-orders/{id}/produce/`, `POST /api/v1/manufacturing/work-orders/{id}/complete/`, `POST /api/v1/manufacturing/work-orders/{id}/cancel/` |
| **Finance (18)** | `GET /api/v1/finance/accounts/`, `GET /api/v1/finance/periods/`, `POST /api/v1/finance/periods/{id}/close/`, `POST /api/v1/finance/periods/{id}/reopen/`, `GET /api/v1/finance/invoices/`, `POST /api/v1/finance/invoices/`, `POST /api/v1/finance/invoices/{id}/void/`, `GET /api/v1/finance/payments/`, `POST /api/v1/finance/payments/`, `GET /api/v1/finance/journal-entries/`, `POST /api/v1/finance/journal-entries/`, `POST /api/v1/finance/journal-entries/{id}/submit/`, `POST /api/v1/finance/journal-entries/{id}/post/`, `POST /api/v1/finance/journal-entries/{id}/reverse/`, `GET /api/v1/finance/reports/trial-balance/`, `GET /api/v1/finance/reports/account-ledger/`, `GET /api/v1/finance/reports/ar-aging/`, `GET /api/v1/finance/reports/inventory-valuation/` |
