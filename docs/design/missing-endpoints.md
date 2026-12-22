# Missing Backend Endpoints Required for Phase 8 (Proposed for Step 2)

During endpoint audit, `backend/apps/reporting/urls.py` has zero routes, `/api/v1/audit/logs/` is restricted to `admin`/`manager`, and detail pages need linked Order-to-Cash lifecycle metadata and search filters.

All proposed endpoints are **read-only (`GET`)**, **company-scoped (`company_code`)**, **RBAC-enforced**, and will be added to [openapi.yaml](../api/openapi.yaml) with PostgreSQL tests in Step 2.

---

## 1. Dashboard Summary (`GET /api/v1/reporting/dashboard/`)

- **Permissions:** `IsAuthenticated` active user; each KPI and "Needs attention" row is computed only when the caller's role is permitted to view that domain (unauthorized KPI objects return `null` instead of leaking counts or balances).
- **Real Queries Returned:**
  - `warehouse_label`: active primary warehouse name/code (e.g., `"Main Timber Yard (WH-MAIN)"`)
  - `kpis`:
    - `open_orders_count`, `reserved_orders_count`, `in_production_count` (`sales` role sees own orders only)
    - `below_reorder_count`, `below_reorder_summary` (top low-stock product names)
    - `pending_approvals_count` (submitted `PurchaseRequisition` + submitted manual `JournalEntry` count)
    - `receivables_total`, `overdue_receivables_total`, `overdue_invoices_count`
  - `pipeline` (`Order-to-cash pipeline` card): `{ "reserved": N, "in_production": N, "dispatched": N, "invoiced": N }`
  - `valuation_by_type` (`Inventory valuation by category` focused chart): `[{ "product_type": "raw_material", "total_value": "..." }, ...]`
  - `needs_attention`: top actionable rows (`Awaiting approval`, `Ready to dispatch`, `Shortage`, `Overdue`) with `document_number`, `issue`, `status_label`, `severity`, and frontend `route`.

---

## 2. Global Search (`GET /api/v1/reporting/search/?q=<term>`)

- **Permissions:** `IsAuthenticated`. Searches `company_code=request.user.company_code` across Products/SKUs, Sales Orders (`created_by=user` for `sales`), Purchase Requisitions, Purchase Orders, Work Orders, and Invoices. Each category executes only if `request.user.role` may read that module; returns max 5 items per category.

---

## 3. Sales Order Lifecycle (`GET /api/v1/sales/orders/<uuid:pk>/lifecycle/`)

- **Permissions:** Uses existing `SalesOrderObjectPermission` (`sales` sees own orders only; cross-company returns `404`).
- **Response:** Returns the 5 Order-to-Cash stages (`reserved`, `procurement`, `production`, `dispatched`, `invoiced`) with boolean completion/active flags, timestamps, and linked document references (`requisition_number`, `work_order_number`, `invoice_number`).

---

## 4. Entity Audit Timeline (`GET /api/v1/audit/entity-timeline/?target_type=<type>&target_id=<uuid>`)

- **Permissions:** `IsAuthenticated`. Verifies caller has object-level read access to `(target_type, target_id)` inside `company_code` before returning matching `AuditLog` entries, enabling non-admin detail pages (`SalesOrder`, `PurchaseRequisition`, `WorkOrder`, `Invoice`) to display their Activity Timeline safely without exposing global `/audit/logs/`.

---

## 5. List Search Parameters (`?search=`)

Add parameterized `icontains` `?search=` filters to existing list endpoints for filter bars:
- `inventory`: `/products/` and `/stock/` (`sku`, `name`)
- `sales`: `/orders/` (`order_number`, `customer__name`)
- `procurement`: `/requisitions/` (`requisition_number`, `reason`) and `/purchase-orders/` (`po_number`)
- `manufacturing`: `/work-orders/` (`work_order_number`, `product__sku`)
- `finance`: `/invoices/` (`invoice_number`, `customer__name`)
