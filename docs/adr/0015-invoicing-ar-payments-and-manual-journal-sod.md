# ADR-0015: Customer Invoicing, Payment Concurrency, and Manual Journal Separation of Duties

- **Status:** Accepted
- **Date:** 2026-12-15

## Context

In Phase 7b, customer invoicing must enforce 1:1 correspondence with dispatched sales orders, sequential gap-free invoice numbers, optional configurable tax calculation, partial customer payments without overpayment under concurrent requests, financial reporting, and separation of duties on manual ledger entries.

## Decision

- **1:1 Invoice-to-Order & Locked Counter:** `finance.Invoice` holds a `OneToOneField` to `sales.SalesOrder` and a unique `(company_code, idempotency_key)` constraint. `create_invoice_from_sales_order` locks the target `SalesOrder` (`select_for_update()`) inside `transaction.atomic()` and allocates `invoice_number` from `finance.CompanySequence` (`select_for_update()`).
- **Price Snapshot & Tax Rate:** Invoice lines copy `unit_price_snapshot`, `quantity`, `currency`, and `line_total` directly from `SalesOrderLine`. Flat sales tax applies `settings.ERP_DEFAULT_TAX_RATE` (`0.00` by default) to compute `tax_amount = round_money(subtotal * tax_rate)` and posts `DR 1100 AR`, `CR 4000 Revenue`, and `CR 2100 Sales Tax Payable` (when `tax_amount > 0`). Voiding is allowed only on unpaid `ISSUED` invoices via a GL reversal entry (`reverse_journal_entry`).
- **Overpayment Prevention Under Concurrency:** `record_customer_payment` acquires `select_for_update()` on `Invoice` (`_lock_invoice_for_payment`), verifies `amount <= balance_due`, increments `amount_paid`, transitions `ISSUED -> PARTIALLY_PAID -> PAID`, and posts `DR 1000 Cash` / `CR 1100 AR` in one atomic transaction, backed by DB constraint `amount_paid <= total_amount`.
- **Manual Journal Separation of Duties:** Manual entries follow `draft -> submitted -> posted`. `post_manual_journal` raises `SeparationOfDutiesError` (`403`) if `entry.created_by_id == actor.id`, reinforced by PostgreSQL `CheckConstraint` `finance_manual_journal_sod` (`is_manual=False OR posted_by IS NULL OR created_by <> posted_by`).

## Alternatives Considered

1. **Allowing multiple partial invoices per sales order:** Deferred beyond MVP to match the core order-to-cash flow cleanly (`1 order -> 1 dispatch -> 1 invoice`).
2. **PostgreSQL `SERIAL` sequences per tenant:** Rejected in favor of a locked `CompanySequence` row because multi-company support requires independent per-company counters without dynamic DDL.

## Consequences

- **Positive:** Eliminates duplicate invoices, invoice-number races, concurrent overpayments, and self-posted manual journals both in services and in the database schema.
- **Negative:** All invoicing and payment mutations on a given order/invoice serialize cleanly on row locks.
