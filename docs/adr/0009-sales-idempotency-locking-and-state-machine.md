# ADR-0009: Sales Order Idempotency, Deterministic Locking, and State Machine

- **Status:** Accepted
- **Date:** 2026-12-08

## Context

Retrying a `POST /api/v1/sales/orders/` request after a network timeout or parallel double-submit must never create duplicate orders or double-reserve inventory. Multi-line orders reserving overlapping SKUs in opposite order also risk PostgreSQL deadlocks (`40P01`), and sales order prices must remain stable even when catalog prices change later.

## Decision

- Require an `Idempotency-Key` header on `POST /api/v1/sales/orders/`, backed by `sales.IdempotencyRecord` with a `UniqueConstraint(fields=["user", "endpoint", "idempotency_key"])`, SHA-256 canonical request hash, and cached response status/body.
- Perform the `IdempotencyRecord` insert inside a savepoint (`transaction.atomic()`) at the start of order creation:
  - Parallel duplicate requests block on PostgreSQL's unique index until the first commits or rolls back.
  - Same key + matching hash returns the original stored `201` response without creating a second order.
  - Same key + different hash returns `409 Conflict` (`idempotency_conflict`).
  - Failed order creations roll back the entire `transaction.atomic()`, preventing broken partial records or poisoned keys.
- Lock multi-item `StockBalance` rows via `inventory.services.reserve_stock_batch` / `release_reservation_batch` / `issue_reserved_stock_batch` in deterministic `(product_id, warehouse_id)` sorted order (`SELECT ... FOR UPDATE`).
- Enforce an explicit state machine (`DRAFT -> RESERVED | CANCELLED`, `RESERVED -> DISPATCHED | CANCELLED`), snapshot `unit_price` and `currency` onto `SalesOrderLine` at order creation, and compute totals using `Decimal` with `ROUND_HALF_UP` to `0.01`.

## Alternatives Considered

1. **Redis-only idempotency cache:** Rejected because cache eviction or split failure modes can diverge from PostgreSQL transaction commit state.
2. **In-application mutex for deadlock avoidance:** Rejected because multi-worker Gunicorn processes require database-level lock ordering across connections.

## Consequences

- **Positive:** Exactly-once order semantics under concurrent retries, zero deadlocks on multi-SKU orders, immutable historical order pricing, and atomic stock transitions.
- **Negative:** `IdempotencyRecord` rows grow with order creation volume and should be pruned via retention policy after a safe window in production.
