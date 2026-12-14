# ADR-0010: Procurement Separation of Duties and Idempotent Partial Receipts

- **Status:** Accepted
- **Date:** 2026-12-15

## Context

Procurement controls cash outflow and physical stock intake. Allowing a single user to request and approve purchases—or create and issue a purchase order—enables unauthorized spend. Furthermore, warehouse deliveries arrive in partial shipments over unreliable networks where retrying a goods receipt request must never double-credit inventory.

## Decision

- Enforce **separation of duties** in both `procurement.services` and PostgreSQL `CheckConstraint`s:
  - `approve_requisition` and `reject_requisition` reject `actor.id == requisition.requested_by_id` with `403 separation_of_duties_violation`; DB constraint `procurement_req_separation_of_duties` enforces `reviewed_by != requested_by`.
  - `issue_purchase_order` rejects `actor.id == po.created_by_id` with `403 separation_of_duties_violation`; DB constraint `procurement_po_separation_of_duties` enforces `issued_by != created_by`.
- Lock `PurchaseRequisition` with `select_for_update()` inside `transaction.atomic()` during approval/rejection so concurrent approvals serialize and exactly one succeeds (`409` for the second).
- Enforce explicit state machines on `PurchaseRequisition` (`draft -> submitted -> approved | rejected`, `approved -> converted`) and `PurchaseOrder` (`draft -> issued | cancelled`, `issued -> partially_received | received | cancelled`, `partially_received -> partially_received | received`).
- Protect `GoodsReceipt` with both a unique `receipt_number` per company and a savepoint-guarded `Idempotency-Key` per `(company_code, purchase_order, idempotency_key)` + SHA-256 `request_hash`, backed by `PurchaseOrderLine` `CheckConstraint(quantity_received <= quantity_ordered)` and atomic `inventory.services.record_stock_receipt` calls.

## Alternatives Considered

1. **Role-only approval checks without creator checks:** Rejected because two duties held by the same role or an admin/manager creating a requisition could self-approve without detection.
2. **Allowing direct stock receipt edits without PO line tracking:** Rejected because partial receipts require cumulative `quantity_received <= quantity_ordered` tracking.

## Consequences

- **Positive:** Dual-control compliance at both service and DB constraint layers, safe concurrent approvals, and exact partial/idempotent goods receipt accounting.
- **Negative:** Testing and manual workflows require at least two distinct user accounts (requester/creator vs. approver/issuer).
