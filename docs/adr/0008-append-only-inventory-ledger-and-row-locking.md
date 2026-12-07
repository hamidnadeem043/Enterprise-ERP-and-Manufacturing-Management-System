# ADR-0008: Append-Only Inventory Ledger and Pessimistic Row Locking

- **Status:** Accepted
- **Date:** 2026-12-08

## Context

In an ERP and manufacturing system, inventory quantities must remain strictly consistent across concurrent sales reservations, production issues, goods receipts, and cycle-count adjustments. Mutable stock rows alone lose movement history, and optimistic checks without row locking allow concurrent requests to oversell stock under PostgreSQL `READ COMMITTED`.

## Decision

- Model all stock movements in an append-only ledger (`inventory.InventoryTransaction`) storing signed `quantity_delta` and `reserved_delta` values with `DecimalField(max_digits=14, decimal_places=4)`.
- Enforce ledger immutability at three layers: model `save()`/`delete()`, queryset `update()`/`delete()`, and a PostgreSQL `BEFORE UPDATE OR DELETE` trigger (`inventory_ledger_immutable`).
- Maintain a materialized summary table (`inventory.StockBalance`) updated inside the same `transaction.atomic()` block as each `InventoryTransaction`, guarded by database `CheckConstraint`s (`quantity_on_hand >= 0`, `quantity_reserved >= 0`, `quantity_on_hand >= quantity_reserved`).
- Acquire pessimistic row locks via `StockBalance.objects.select_for_update()` inside `transaction.atomic()` before reading and mutating stock balances.

## Alternatives Considered

1. **Deriving balances on every read by summing the ledger without a summary table or row lock:** Rejected because concurrent transactions inserting into an append-only table cannot lock non-existent rows, allowing race conditions and negative balances under `READ COMMITTED`.
2. **Optimistic locking (version column retries):** Rejected for core reservation/issue paths because high contention causes client-visible retries whereas pessimistic `SELECT ... FOR UPDATE` serializes competing reservations deterministically.

## Consequences

- **Positive:** Zero overselling or negative stock under concurrent load, complete movement auditability, and fast stock reads.
- **Negative:** Competing transactions targeting the exact same `(product, warehouse)` serialize on its `StockBalance` row lock for the duration of the transaction.
