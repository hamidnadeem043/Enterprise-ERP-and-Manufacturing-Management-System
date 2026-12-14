# ADR-0011: Manufacturing BOM Costing, Cycle Safety, and Production Atomicity

- **Status:** Accepted
- **Date:** 2026-12-15

## Context

Manufacturing work orders consume reserved raw materials and components while producing finished goods. Catalog component costs can fluctuate over time, partial production runs introduce potential rounding drift, and cyclic BOM references would cause infinite recursion during MRP explosion.

## Decision

- **BOM Versioning & Cycle Prevention:** Enforce at most one active BOM per `(company_code, product)` via partial unique constraint (`mfg_one_active_bom_per_product`), and run graph DFS cycle detection (`_assert_no_bom_cycle`) on creation and activation to reject direct (`A -> A`) and indirect (`A -> B -> C -> A`) loops.
- **Component Cost Snapshot & Rollup Costing:** Snapshot each BOM component's `unit_cost` onto `WorkOrderComponent.unit_cost_snapshot` at work order creation time (`DecimalField(14, 4)`). During `record_production`:
  - Compute cumulative component consumption per run as `round(quantity_required * new_total_produced / quantity_planned, 0.0001, ROUND_HALF_UP) - quantity_consumed`, guaranteeing that partial runs sum to `100%` of `quantity_required` upon full completion without rounding remainder.
  - Compute `consumed_cost = sum(round(consume_qty * unit_cost_snapshot, 0.0001, ROUND_HALF_UP))` and `unit_cost_computed = round(consumed_cost / quantity_produced, 0.0001, ROUND_HALF_UP)`.
  - Record `unit_cost_computed` on the finished-good `InventoryTransaction` receipt and accumulate `WorkOrder.total_consumed_cost` / `actual_unit_cost`.
- **Single-Transaction Atomicity & Idempotency:** `release_work_order` reserves all components via `inventory.services.reserve_stock_batch` (deterministic sorted `SELECT ... FOR UPDATE`); if any component is short, the transaction rolls back completely and `propose_requisition_for_shortage` reports shortages / creates an optional draft requisition. `record_production` consumes reserved components (`issue_reserved_stock_batch`) and receives finished goods (`record_stock_receipt`) inside one `transaction.atomic()`, protected by `ProductionRecord` `Idempotency-Key`.

## Alternatives Considered

1. **Valuing finished goods using live catalog `Product.unit_cost` at production time:** Rejected because mid-flight supplier cost changes would skew WIP valuation relative to the released work order's component cost basis.
2. **Separate API calls for material issue and finished-good receipt:** Rejected because a failure between steps would leave materials consumed without recording finished goods.

## Consequences

- **Positive:** Deterministic WIP valuation, zero rounding drift across partial runs, deadlock-free component locking, and exact-once production accounting.
- **Negative:** Overhead and labor cost allocation are deferred beyond MVP; finished-good cost reflects direct BOM material/component costs.
