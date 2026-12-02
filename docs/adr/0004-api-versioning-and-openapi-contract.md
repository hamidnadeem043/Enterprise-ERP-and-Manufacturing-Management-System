# ADR-0004: URL-Versioned API (/api/v1) and Generated OpenAPI Contract

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

The React + TypeScript frontend and future integrations need a stable, strongly typed HTTP contract that stays synchronized with backend serializers and views.

## Decision

- Mount all domain endpoints under `/api/v1/<module>/`.
- Generate and validate the OpenAPI 3 schema automatically via `drf-spectacular` (`/api/v1/schema/` and `manage.py spectacular --validate`).
- Verify schema generation in CI and use the exported OpenAPI specification for frontend contract tests in later phases.

## Alternatives Considered

1. **Hand-written OpenAPI YAML:** Rejected because manual specs drift from Django serializers and views.
2. **Header-based API versioning:** Rejected as harder to debug, cache, and inspect in browser/proxy logs than explicit `/api/v1/` path prefixing.

## Consequences

- **Positive:** Single source of truth for API endpoints, request/response shapes, and automated contract validation.
- **Negative:** Endpoints must annotate non-obvious serializer shapes with `@extend_schema` as views are added.
