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
    2. **Consumer Contract Suite (`frontend/src/api/__tests__/consumer-contract.test.ts`):** Parses `docs/api/openapi.yaml` inside Vitest and verifies every path, HTTP method, required header (`Idempotency-Key`, `X-CSRFToken`), request body property, and response schema field relied on by React components/pages actually exists with compatible types.
    3. **Provider Schema Conformance Suite (`backend/config/tests/test_openapi_contract.py`):** Executes real authenticated requests across all 9 modules against PostgreSQL 16 and validates every JSON response payload via `jsonschema` directly against its declared OpenAPI 3 component schema.
