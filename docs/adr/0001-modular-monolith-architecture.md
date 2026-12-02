# ADR-0001: Modular Monolith Architecture

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

The Enterprise ERP and Manufacturing Management System spans nine tightly related bounded contexts: `accounts`, `sales`, `inventory`, `procurement`, `manufacturing`, `finance`, `workflow`, `audit`, and `reporting`. Core business flows—such as order-to-cash—must guarantee ACID atomicity across stock reservation, work order execution, invoicing, and double-entry general ledger posting.

## Decision

Build a **modular monolith** in Django:
- Each bounded context is an isolated Django app under `backend/apps/<module>/`.
- Modules expose a public service boundary (`services.py` and `selectors.py`).
- Cross-module interaction occurs exclusively through service-layer functions or in-process domain events inside a single `transaction.atomic()` boundary.
- Modules never import another module's `models.py` directly in views or mutate another module's database tables directly.

## Alternatives Considered

1. **Microservices from day one:** Rejected due to distributed transaction complexity (2PC/Sagas across stock and GL), operational overhead for a single-team capstone, and network latency across synchronous order-to-cash steps.
2. **Unstructured monolithic Django project:** Rejected because tight cross-app model coupling makes future extraction, testing, and separation of duties difficult to enforce.

## Consequences

- **Positive:** Single-database `transaction.atomic()` guarantees strong consistency between inventory and finance; simple single-command deployment via Docker Compose; straightforward refactoring to services later if scale demands.
- **Negative:** Discipline is required in code reviews and tests to prevent cross-module model imports or bypassing `services.py`.
