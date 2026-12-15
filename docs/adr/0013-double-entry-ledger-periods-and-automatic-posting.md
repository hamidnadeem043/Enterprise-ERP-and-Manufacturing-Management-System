# ADR-0013: Double-Entry General Ledger, Accounting Periods, and Automatic Postings

- **Status:** Accepted
- **Date:** 2026-12-15

## Context

Financial integrity requires every goods receipt, manufacturing output, and sales dispatch to produce balanced general ledger journal entries inside the same database transaction as the physical inventory and operational changes, while preventing unauthorized tampering or posting into closed fiscal periods.

## Decision

- **Immutable Double-Entry Ledger:** `finance.JournalEntry` and `finance.JournalLine` enforce positive XOR debit/credit (`CHECK` constraints), equal debits and credits checked in `finance.services` AND verified at commit time in PostgreSQL via `DEFERRABLE INITIALLY DEFERRED` constraint triggers (`finance_journalentry_balanced`, `finance_journalline_balanced`), and post-commit append-only immutability via `BEFORE UPDATE OR DELETE` PostgreSQL triggers.
- **Reversal-Only Corrections:** Posted entries are never mutated or deleted. Corrections create a new posted reversal `JournalEntry` with `reversed_entry` linked 1:1 (preventing duplicate reversals) and swapped debit/credit lines.
- **Fiscal Period Control:** `finance.AccountingPeriod` bounds posting dates (`open` vs `closed`). Closing or reopening requires `manager` or `finance` role and writes audit log entries. Posting into a closed period raises `ClosedAccountingPeriodError`, rolling back the entire enclosing `transaction.atomic()` business operation.
- **Idempotent Automatic Postings:** Each operational event posts through `post_automatic_journal_entry` protected by a partial unique constraint on `(company_code, source_type, source_id, event)`:
  - Goods receipt: `DR 1200 Raw Material Inventory`, `CR 2000 GRNI` (PO line cost snapshot).
  - Production receipt: `DR 1210 Finished Goods Inventory`, `CR 1200 Raw Material Inventory` (actual consumed cost).
  - Sales dispatch: `DR 5000 Cost of Goods Sold`, `CR 1210/1200 Inventory` (moving weighted-average cost).

## Alternatives Considered

1. **Asynchronous outbox/Celery workers for GL postings:** Deferred because out-of-band failures would temporarily leave stock and GL out of sync, whereas in-transaction posting guarantees immediate atomic consistency.
2. **Soft-deleting or updating posted journal lines for adjustments:** Rejected for violating auditability and accounting immutability; reversal entries preserve the full trail.

## Consequences

- **Positive:** Strong database-level protection against unbalanced commits, tampered ledger history, duplicate automatic postings, and closed-period mutations.
- **Negative:** All operational transactions touching stock valuation depend on having an open accounting period for the posting date.
