# ADR-0002: Single Company and Currency MVP with Multi-Tenant Extensibility

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

The MVP targets one manufacturing company (synthetic furniture factory) operating in one functional currency (`USD`). However, the architecture must support evolving into a multi-company, multi-currency, multi-tenant SaaS product without a full rewrite.

## Decision

- Operate MVP with `ERP_COMPANY_NAME` and `ERP_BASE_CURRENCY=USD` configured at the environment level.
- Represent all monetary values exclusively with `DecimalField` (never `float`), using `ROUND_HALF_UP` to 2 decimal places for invoice/ledger totals and 4 decimal places for unit costs where needed.
- Design domain models (starting Phase 2+) with explicit `company_code` / `tenant_id` scoping hooks in selectors and service signatures (defaulting to the single MVP company), and store explicit `currency` (`CharField(max_length=3)`) on financial documents and ledger lines rather than assuming an implicit global currency in database columns.

## Alternatives Considered

1. **Full multi-tenant row-level security and FX engine in MVP:** Rejected as premature complexity that bloats UI, auth, and revaluation logic before core order-to-cash correctness is proven.
2. **Hardcoding a single implicit company and currency with no schema fields:** Rejected because adding `currency` and `company` columns to append-only ledger tables later requires costly backfills and breaking API changes.

## Consequences

- **Positive:** Clean, focused MVP UX and fast delivery while preserving forward-compatible data contracts (`currency` on transactions, service-level scope context).
- **Negative:** Slightly wider tables and extra explicit `currency` validations in Phase 7 even when only `USD` is active.
