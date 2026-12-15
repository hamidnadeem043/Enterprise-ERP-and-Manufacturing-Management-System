# STRIDE Threat Model — Enterprise ERP & Manufacturing Management System

This living threat model is mapped to OWASP Top 10 and updated with each build phase.

## Scope & Trust Boundaries (Phase 2 Updated)

1. **Browser <-> Frontend Nginx (`127.0.0.1:8080` / Production Reverse Proxy):** Untrusted public/client traffic enters over HTTPS (TLS terminated at reverse proxy in production).
2. **Frontend Nginx <-> Django Backend (`backend:8000`):** Internal Docker bridge (`erp_internal`). API calls under `/api/v1/*` and `/health`.
3. **Django Backend <-> PostgreSQL (`db:5432`):** Internal Docker bridge (`erp_internal`). Not exposed on host ports. Connected as least-privilege `erp_app` role.
4. **Prometheus <-> Django `/metrics`:** Internal scrape authenticated via `METRICS_AUTH_TOKEN` bearer token when enabled.

## STRIDE Analysis

| Category | Threat | Mitigation Implemented / Planned | OWASP Mapping |
|---|---|---|---|
| **Spoofing** | Forged identity, credential stuffing, stolen refresh tokens | Deny-by-default DRF (`IsAuthenticated`), Argon2id password hashing, 12-char validator, IP login throttling (`5/min`), 5-attempt lockout (`15 min` `locked_until`), memory-only 15m JWT access token, `HttpOnly`/`Secure`/`SameSite=Strict` refresh cookie scoped to `/api/v1/accounts/auth/` with rotation & blacklisting, `@csrf_protect` on `/refresh/` & `/logout/`. | A07 Identification & Authentication Failures |
| **Tampering** | Modified API requests, CSRF on cookie auth, audit log alteration, SQL injection | Strict DRF serializer validation, ORM-only queries, `@csrf_protect` + `X-CSRFToken` on cookie endpoints, `AuditLog` immutability (ORM + PostgreSQL `BEFORE UPDATE OR DELETE` trigger), `transaction.atomic()` + `select_for_update()` (Phases 3–7). | A03 Injection, A04 Insecure Design, A08 Software & Data Integrity Failures |
| **Repudiation** | Unattributed logins, failures, role changes, or approvals | `audit.AuditLog` records `actor`, `actor_username`, `actor_role`, `action`, `target_type`, `target_id`, redacted `before_values`/`after_values`, `ip_address`, `user_agent`, `trace_id`, and `created_at` for logins, failures, lockouts, refreshes, logouts, user creations, role/status updates, and password changes. | A09 Security Logging & Monitoring Failures |
| **Information Disclosure** | Stack traces, SQL errors, user enumeration, secret leakage | Generic `401 Invalid credentials.` for unknown users/bad passwords (no enumeration), centralized exception handler (`trace_id` only), log & audit `REDACTED_KEYS` masking, `DEBUG=False` in test/prod, `/metrics` bearer token protection, DB not exposed publicly. | A01 Broken Access Control, A02 Cryptographic Failures, A05 Security Misconfiguration |
| **Denial of Service** | Brute-force login flooding, **username lockout abuse (account DoS)**, oversized payloads | `LoginRateThrottle` (`5/minute` per IP) limits brute-force velocity and slows targeted username lockout abuse; 5-attempt lockout auto-expires after `15 minutes`; explicit admin unlock endpoint (`POST /api/v1/accounts/users/<id>/unlock/`) restores locked accounts with `accounts.user_unlocked` audit trail; `AnonRateThrottle` (`30/minute`), `UserRateThrottle` (`300/minute`), 2 MiB `DATA_UPLOAD_MAX_MEMORY_SIZE`, `FILE_UPLOAD_MAX_MEMORY_SIZE=0`, Gunicorn request timeout. | A04 Insecure Design, A05 Security Misconfiguration |
| **Elevation of Privilege** | IDOR on user IDs, horizontal/vertical RBAC bypass, self-deactivation, container/DB breakout | `RolePermission` deny-by-default on every view, `IsSelfOrAdminOrManager` + `company_code` scoping on `/users/<id>/`, admins blocked from self-demotion/self-deactivation, non-root containers, `cap_drop: ALL`, `no-new-privileges`, least-privilege `erp_app` DB role, separation of duties (Phase 5). | A01 Broken Access Control |

## Phase 3 Controls (Inventory & Concurrency)
- **Race-Condition Overselling / Negative Stock (Tampering / Elevation):** Serialized by `StockBalance.objects.select_for_update()` inside `transaction.atomic()`, backed by PostgreSQL `CheckConstraint`s (`quantity_on_hand >= 0`, `quantity_reserved >= 0`, `quantity_on_hand >= quantity_reserved`).
- **Stock Ledger Tampering (Repudiation / Tampering):** `InventoryTransaction` is append-only at ORM (`LedgerImmutabilityError`) and PostgreSQL trigger (`inventory_ledger_immutable`) levels; adjustments require notes and write `AuditLog` entries with before/after quantities.

## Phase 4 Controls (Sales Orders, Idempotency & Deadlocks)
- **Idempotency Replay / Payload Tampering (Tampering / DoS):** `Idempotency-Key` is scoped per `(user, endpoint, idempotency_key)` with a DB unique constraint and SHA-256 request hash; identical retries return the cached response without duplicate reservations, while differing payloads for an existing key fail with `409 Conflict`.
- **Multi-Item Deadlocks (DoS / Correctness):** `reserve_stock_batch`, `release_reservation_batch`, and `issue_reserved_stock_batch` acquire `SELECT ... FOR UPDATE` locks in deterministic `(product_id, warehouse_id)` order.
- **Horizontal Order IDOR & Dispatch Separation (Elevation of Privilege):** `SalesOrderObjectPermission` restricts `sales` users to their own `created_by` orders (`403` on peer orders, `404` across companies), and restricts `/dispatch/` to `warehouse`, `manager`, and `admin` roles.
- **Price Tampering (Tampering):** `SalesOrderLine` snapshots `unit_price` and `currency` from `Product` server-side; client price overrides are not accepted.

## Phase 5 Controls (Procurement, Separation of Duties & Goods Receipts)
- **Self-Approval / Unauthorized Spend (Elevation of Privilege / Repudiation):** Enforced in `procurement.services` (`SeparationOfDutiesError`, HTTP 403) and PostgreSQL check constraints (`procurement_req_separation_of_duties`, `procurement_po_separation_of_duties`) ensuring requesters/creators can never approve, reject, or issue their own documents.
- **Approval Race & Duplicate Goods Receipt (Tampering):** Concurrent requisition approvals serialize on `PurchaseRequisition.objects.select_for_update()`; `GoodsReceipt` enforces unique `receipt_number` and `Idempotency-Key` + SHA-256 request hash per `(company_code, purchase_order)` alongside `quantity_received <= quantity_ordered` DB constraint (`OverReceiptError` 409).
- **Least-Privilege Separation of Warehouse vs. Procurement (Elevation of Privilege):** Only `warehouse`, `manager`, and `admin` can record `/receive/` receipts; `procurement` cannot self-receive physical inventory, and `sales`/`production` cannot mutate procurement records.

## Phase 6 Controls (Manufacturing, BOMs & Work Orders)
- **Infinite Recursion / BOM Cycle DoS (Denial of Service):** `create_bom` and `activate_bom` execute DFS cycle detection (`_assert_no_bom_cycle`) and `explode_bom_requirements` enforces a recursion path guard, rejecting direct and indirect BOM loops with `400 bom_cycle_detected`.
- **Work Order Over-Reserve / Over-Production / Duplicate Output (Tampering):** Component reservations use deterministic sorted `SELECT ... FOR UPDATE` (`reserve_stock_batch`); `WorkOrder` enforces `quantity_produced <= quantity_planned` in both services (`OverProductionError` `409`) and DB constraint (`mfg_wo_never_over_produce`); `ProductionRecord` enforces per-work-order `Idempotency-Key` + SHA-256 request hash (`409` on payload mismatch).
- **Cost & RBAC Integrity (Elevation / Tampering):** Component `unit_cost` is snapshotted server-side onto `WorkOrderComponent`; only `production`, `manager`, and `admin` may mutate BOMs/work orders (`warehouse`, `procurement`, `finance` read-only; `sales` denied `403`; cross-company `404`).

## Phase 7a Controls (Double-Entry Ledger, Periods & Valuation)
- **Unbalanced / Tampered General Ledger (Tampering / Repudiation):** `JournalLine` enforces positive exclusive-OR debit/credit (`finance_jline_xor_debit_credit`); PostgreSQL `DEFERRABLE INITIALLY DEFERRED` constraint triggers (`finance_journalentry_balanced`, `finance_journalline_balanced`) reject unbalanced commits even from raw SQL; `BEFORE UPDATE OR DELETE` triggers block modifications or deletions of posted `JournalEntry` and `JournalLine` rows (corrections require reversal entries).
- **Double-Posting & Backdated Closed-Period Manipulation (Tampering):** Automatic postings enforce unique `(company_code, source_type, source_id, event)` (`finance_unique_source_posting`); posting into a `CLOSED` accounting period raises `ClosedAccountingPeriodError` inside `transaction.atomic()`, rolling back the goods receipt, production record, or sales dispatch atomically; period close/reopen requires `manager` or `finance` role and writes `AuditLog` entries.
- **Privilege Scope on Financial Data (Elevation / Info Disclosure):** Operational roles (`sales`, `warehouse`, `procurement`, `production`) receive `403` on `/api/v1/finance/*`; `admin` is read-only; cross-company lookups return `404`.

## Phase 7b Controls (Invoicing, Customer Payments, Reports & Manual Journals)
- **Duplicate Invoicing & Race Overpayment (Tampering / DoS):** `Invoice` enforces 1:1 `sales_order` uniqueness and per-company `Idempotency-Key` + SHA-256 request hash; `create_invoice_from_sales_order` locks `SalesOrder` and `CompanySequence` via `select_for_update()`. `CustomerPayment` locks `Invoice` via `select_for_update()`, rejects `amount > balance_due` (`409 overpayment_not_allowed`), and is backed by DB check constraint `finance_invoice_paid_bounds` (`0 <= amount_paid <= total_amount`).
- **Self-Approved Manual Ledger Entries (Elevation of Privilege / Repudiation):** Manual journals require `draft -> submitted -> posted`; `post_manual_journal` rejects `created_by == actor` (`403 finance_separation_of_duties`) alongside DB constraint `finance_manual_journal_sod`. Invoice creation, voiding, payments, and manual journal lifecycle write `AuditLog` entries.
- **Tax / Price Tampering (Tampering):** Invoice amounts copy server-side `SalesOrderLine` snapshots and compute tax exclusively from `settings.ERP_DEFAULT_TAX_RATE`.

## Open Items for Upcoming Phases
- Phase 8: Document frontend memory-only token handling, XSS prevention, and CSP alignment.
- Phase 9: Complete final production threat review and load/observability verification.
