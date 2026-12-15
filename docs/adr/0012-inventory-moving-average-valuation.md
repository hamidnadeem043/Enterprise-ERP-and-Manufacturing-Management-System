# ADR-0012: Inventory Valuation via Moving Weighted-Average Cost

- **Status:** Accepted
- **Date:** 2026-12-15

## Context

To maintain accurate inventory sub-ledger valuation and post balanced general ledger entries for goods receipts, manufacturing production runs, and sales dispatches, each `(product, warehouse)` stock balance needs a deterministic cost basis updated atomically with stock movements.

## Decision

- **Moving Weighted-Average Cost per `(product, warehouse)`:** Maintain `average_unit_cost` (`DecimalField(14, 4)`) and `inventory_value` (`DecimalField(14, 2)`) on `inventory.StockBalance` inside the same `select_for_update()` `transaction.atomic()` movement helper (`_apply_moving_average_valuation`) as every receipt, production receipt, issue, dispatch, and positive/negative adjustment.
- **Receipt Rule:** Adding `Q_in` units with incoming value `V_in` (`round_money(Q_in * unit_cost)` or explicit `total_cost` such as exact production consumed cost) sets `inventory_value += V_in` and `average_unit_cost = round_4dp(inventory_value / new_on_hand)`.
- **Issue Rule:** Issuing `Q_out` units deducts `V_out = round_money(Q_out * average_unit_cost)` (or the full remaining `inventory_value` when `new_on_hand == 0` so zero residual pennies remain) and recomputes `average_unit_cost = round_4dp(new_inventory_value / new_on_hand)`. Each `InventoryTransaction` records its `unit_cost` (`4dp`) and `total_cost` (`2dp`).
- **Rounding Rules:** All inventory value amounts and GL postings use `ROUND_HALF_UP` to 2 decimal places (`USD`), while unit costs and average costs use `ROUND_HALF_UP` to 4 decimal places.

## Alternatives Considered

1. **FIFO (First-In, First-Out) Cost Layers:** Deferred as a future option (`CostLayer` receipt queue consumed oldest-first). Moving weighted-average is simpler to reconcile 1:1 with `StockBalance`, avoids managing per-receipt open layer fragmentation across partial issues, and guarantees exact sub-ledger tie-out to the GL Inventory accounts.
2. **Standard Cost with Variance Accounts:** Rejected for MVP as it adds purchase price variance and material usage variance accounts not required by the core flow.

## Consequences

- **Positive:** Inventory sub-ledger valuation (`inventory_value`) always stays synchronized with Inventory GL balances inside a single row-locked transaction, even under concurrent receipts or dispatches at varying prices.
- **Negative:** Retroactive price changes after receipts/issues require explicit inventory revaluation/adjustment journal entries rather than backdated layer recalculation. FIFO remains a viable future extension without changing external API contracts.
