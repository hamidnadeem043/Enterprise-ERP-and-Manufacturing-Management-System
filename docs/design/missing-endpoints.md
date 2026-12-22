# Missing Backend Endpoints Required for Phase 8 (Proposed for Step 2)

During endpoint analysis for Phase 8, `backend/apps/reporting/urls.py` currently has zero routes, `audit` currently restricts `/api/v1/audit/logs/` to `admin` and `manager` roles only, and several list/detail views lack search/lifecycle aggregation needed by the Dashboard, TopBar search, Sales Order stepper, and non-admin Audit Timelines.

All proposed additions below are **strictly read-only (`GET`)**, **company-scoped (`company_code`)**, **RBAC-enforced**, and **documented in `openapi.yaml`**.

---

## 1. Dashboard Summary (`GET /api/v1/reporting/dashboard/`)

- **Permissions:** `IsAuthenticated` + active user. Computes only metrics the caller's role is permitted to view (unauthorized KPI sections return `null` and `permissions` flags indicate visibility).
- **Real Queries (no static placeholders):**
  - `open_orders_count`: `SalesOrder` in `draft` or `reserved` (for `sales`, filtered to `created_by=request.user`). Visible to `sales`, `warehouse`, `finance`, `manager`, `admin`.
  - `below_reorder_count`: `StockBalance` where `(quantity_on_hand - quantity_reserved) <= product.reorder_level`. Visible to all operational roles.
  - `pending_approvals_count`: `PurchaseRequisition(status='submitted')` + `JournalEntry(is_manual=True, status='submitted')` (broken down cleanly). Visible to `procurement`, `finance`, `manager`, `admin`.
  - `receivables_total` & `overdue_receivables_count`: sum of `total_amount - amount_paid` on `Invoice(status__in=['issued', 'partially_paid'])`. Visible to `finance`, `manager`, `admin`.
- **Charts & Needs Attention Data:**
  - `charts.order_pipeline`: counts by `SalesOrder.status` (scoped by role).
  - `charts.inventory_valuation_by_type`: sum of `StockBalance.inventory_value` grouped by `product.product_type` (`raw_material`, `component`, `finished_good`).
  - `needs_attention`: top 10 actionable items sorted by urgency (`low_stock`, `pending_requisition`, `pending_manual_journal`, `overdue_invoice`, `planned_work_order`), filtered strictly to items the caller's role may read.

```json
{
  "kpis": {
    "open_orders_count": 4,
    "reserved_orders_count": 3,
    "below_reorder_count": 2,
    "pending_approvals_count": 3,
    "receivables_total": "1420.00",
    "overdue_invoices_count": 1
  },
  "charts": {
    "order_pipeline": [
      { "status": "draft", "count": 1 },
      { "status": "reserved", "count": 3 },
      { "status": "dispatched", "count": 5 }
    ],
    "inventory_valuation_by_type": [
      { "product_type": "raw_material", "total_value": "2658.00" },
      { "product_type": "component", "total_value": "255.00" },
      { "product_type": "finished_good", "total_value": "1610.00" }
    ]
  },
  "needs_attention": [
    {
      "category": "pending_requisition",
      "reference": "PR-20261215-0001",
      "entity_id": "uuid",
      "summary": "Awaiting manager/procurement approval",
      "severity": "warning",
      "route": "/procurement/requisitions/uuid"
    }
  ]
}
```

---

## 2. Global Search (`GET /api/v1/reporting/search/?q=<term>`)

- **Permissions:** `IsAuthenticated`. Searches `company_code=request.user.company_code` across Products/SKUs, Sales Orders (filtered to `created_by=user` for `sales`), Purchase Requisitions, Purchase Orders, Work Orders, and Invoices.
- **Security:** Each entity bucket executes only if `request.user.role` is allowed to read that resource; returns at most 5 matches per category with `id`, `code`, `label`, `status`, and `route`.

---

## 3. Sales Order Lifecycle Stepper (`GET /api/v1/sales/orders/<uuid:pk>/lifecycle/`)

- **Permissions:** Same `SalesOrderObjectPermission` as `SalesOrderDetailView` (IDOR check ensures `sales` reps only access their own orders; cross-company returns `404`).
- **Why Needed:** The Order-to-Cash UI stepper (`Reserved -> Procurement -> Production -> Dispatched -> Invoiced`) needs linked operational status without letting the frontend import or scrape multiple unauthorized module tables awkwardly:
  - `reserved`: derived from `order.reserved_at` / `order.status`
  - `procurement`: linked `PurchaseRequisition` / `PurchaseOrder` references (`source_reference_type='sales.SalesOrder'` or `manufacturing.WorkOrder` -> `PurchaseRequisition`)
  - `production`: linked `WorkOrder(sales_order=order)` statuses and quantities
  - `dispatched`: derived from `order.dispatched_at` / `order.status`
  - `invoiced`: linked `Invoice(sales_order=order)` ID, `invoice_number`, `status`, and `balance_due` (invoice details shown only if role can read finance; otherwise status flag only).

---

## 4. Entity-Scoped Audit Timeline (`GET /api/v1/audit/entity-timeline/?target_type=<t>&target_id=<uuid>`)

- **Permissions:** `IsAuthenticated`. Allows non-admin operational roles (such as `sales`, `warehouse`, `procurement`, `production`, `finance`) to render the **Activity Timeline** on detail pages (`SalesOrder`, `PurchaseRequisition`, `PurchaseOrder`, `WorkOrder`, `Invoice`, `JournalEntry`) **only after verifying object-level ownership/read authorization** on the target record in `company_code`. Cross-company or unauthorized entity queries return `403`/`404`.

---

## 5. List Query Enhancements (`?search=` on Existing List Views)

Add safe parameterized `icontains` `?search=` filtering on:
- `GET /api/v1/inventory/products/` & `/stock/` (`sku`, `name`)
- `GET /api/v1/sales/orders/` (`order_number`, `customer__name`)
- `GET /api/v1/procurement/requisitions/` (`requisition_number`, `reason`) & `/purchase-orders/` (`po_number`)
- `GET /api/v1/manufacturing/work-orders/` (`work_order_number`, `product__sku`)
- `GET /api/v1/finance/invoices/` (`invoice_number`, `customer__name`)
