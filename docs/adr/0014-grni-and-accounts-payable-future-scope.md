# ADR-0014: GRNI Accrual Accounting and Accounts Payable Deferral

- **Status:** Accepted
- **Date:** 2026-12-15

## Context

In Phase 7a, procurement goods receipts automatically debit `1200 Raw Material Inventory` and credit `2000 Goods Received Not Invoiced (GRNI)` using the PO line unit-cost snapshot. Clearing GRNI requires matching physical receipts against vendor bills (Accounts Payable / 3-way matching across PO, Goods Receipt, and Supplier Invoice).

## Decision

- **GRNI Remains Open Through Order-to-Cash MVP:** In this MVP scope (order-to-cash and manufacturing), `2000 Goods Received Not Invoiced (GRNI)` stays open as a current liability accrual representing unbilled received supplier goods.
- **No Unmatched AP Shortcuts:** Direct manual writes or arbitrary reversals against GRNI are avoided in automated flows; GRNI will be cleared explicitly only when supplier invoicing settles against the received PO lines.

## Future Work (Beyond MVP)

- **Supplier Invoicing & 3-Way Match:** Introduce `procurement.VendorBill` / `finance.SupplierInvoice` matching Purchase Order quantity/price, Goods Receipt quantity, and supplier invoice lines, handling purchase price variance (PPV) if billed price differs from the PO snapshot.
- **Accounts Payable (`2200 Accounts Payable`) & Vendor Payments:** Post `DR 2000 GRNI` / `CR 2200 Accounts Payable` upon vendor bill approval, and `DR 2200 Accounts Payable` / `CR 1000 Cash` upon supplier payment disbursement, alongside an AP Aging report.

## Consequences

- **Positive:** Keeps the inventory-to-GL valuation trail accurate (`Inventory` debited immediately at goods receipt with balanced liability accrual) without premature AP complexity.
- **Negative:** Open GRNI balances persist on the trial balance until supplier invoicing is added in a subsequent release.
