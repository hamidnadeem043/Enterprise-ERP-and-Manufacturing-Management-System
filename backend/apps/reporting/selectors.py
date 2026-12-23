"""Fixed-query-count selectors for role-scoped Dashboard KPIs and Global Search."""
from decimal import Decimal

from django.db.models import Case, Count, DecimalField, F, IntegerField, Q, Sum, When
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.accounts.roles import UserRole
from apps.finance.models import Invoice, InvoiceStatus, JournalEntry, JournalEntryStatus
from apps.finance.permissions import FINANCE_READ_ROLES
from apps.inventory.models import Product, StockBalance, Warehouse
from apps.manufacturing.models import WorkOrder, WorkOrderStatus
from apps.manufacturing.permissions import MANUFACTURING_READ_ROLES
from apps.procurement.models import (
    PurchaseOrder,
    PurchaseRequisition,
    PurchaseRequisitionStatus,
)
from apps.procurement.permissions import PO_READ_ROLES, REQUISITION_READ_ROLES
from apps.sales.models import SalesOrder, SalesOrderStatus
from apps.sales.permissions import SALES_ORDER_READ_ROLES

MAX_SEARCH_RESULTS_PER_TYPE = 10


def build_dashboard_summary(*, user) -> dict:
    """Compute real KPIs, pipeline counts, valuation breakdown, and attention items in fixed SQL."""
    company = user.company_code
    role = user.role
    today = timezone.localdate()

    # Query 1: primary warehouse label
    wh = (
        Warehouse.objects.filter(company_code=company, is_active=True)
        .order_by("code")
        .values("code", "name")
        .first()
    )
    warehouse_label = f"{wh['name']} ({wh['code']})" if wh else "No Active Warehouse"

    # Query 2: Stock below reorder level count + top 3 names + Query 3: valuation by product_type
    low_stock_rows = list(
        StockBalance.objects.filter(company_code=company)
        .annotate(available=F("quantity_on_hand") - F("quantity_reserved"))
        .filter(available__lte=F("product__reorder_level"))
        .order_by("product__sku")
        .values(
            "id",
            "product_id",
            "product__sku",
            "product__name",
            "available",
            "product__reorder_level",
        )[:25]
    )
    below_reorder_count = len(low_stock_rows)
    top_low_names = [row["product__name"] for row in low_stock_rows[:3]]
    below_reorder_summary = (
        ", ".join(top_low_names) if top_low_names else "All items above reorder level"
    )

    valuation_by_type = [
        {
            "product_type": row["product__product_type"],
            "total_value": row["total_value"],
        }
        for row in StockBalance.objects.filter(company_code=company)
        .values("product__product_type")
        .annotate(total_value=Coalesce(Sum("inventory_value"), Decimal("0.00")))
        .order_by("product__product_type")
    ]

    # Query 4: Sales orders counts (scoped to own orders for sales role)
    open_orders_count = None
    reserved_orders_count = None
    dispatched_count = None
    ready_dispatch_rows: list[dict] = []
    if role in SALES_ORDER_READ_ROLES:
        so_qs = SalesOrder.objects.filter(company_code=company)
        if role == UserRole.SALES:
            so_qs = so_qs.filter(created_by=user)
        so_agg = so_qs.aggregate(
            draft=Coalesce(
                Count(
                    Case(When(status=SalesOrderStatus.DRAFT, then=1), output_field=IntegerField())
                ),
                0,
            ),
            reserved=Coalesce(
                Count(
                    Case(
                        When(status=SalesOrderStatus.RESERVED, then=1),
                        output_field=IntegerField(),
                    )
                ),
                0,
            ),
            dispatched=Coalesce(
                Count(
                    Case(
                        When(status=SalesOrderStatus.DISPATCHED, then=1),
                        output_field=IntegerField(),
                    )
                ),
                0,
            ),
        )
        open_orders_count = so_agg["draft"] + so_agg["reserved"]
        reserved_orders_count = so_agg["reserved"]
        dispatched_count = so_agg["dispatched"]
        if role in (UserRole.WAREHOUSE, UserRole.MANAGER, UserRole.ADMIN, UserRole.SALES):
            # Query 5: Ready-to-dispatch sales orders slice
            ready_dispatch_rows = list(
                so_qs.filter(status=SalesOrderStatus.RESERVED)
                .order_by("created_at")
                .values("id", "order_number", "customer__name")[:3]
            )

    # Query 6: Manufacturing work order count + planned/shortage slice
    in_production_count = None
    planned_wo_rows: list[dict] = []
    if role in MANUFACTURING_READ_ROLES:
        wo_qs = WorkOrder.objects.filter(company_code=company)
        wo_agg = wo_qs.aggregate(
            active=Coalesce(
                Count(
                    Case(
                        When(
                            status__in=[WorkOrderStatus.RELEASED, WorkOrderStatus.IN_PROGRESS],
                            then=1,
                        ),
                        output_field=IntegerField(),
                    )
                ),
                0,
            ),
        )
        in_production_count = wo_agg["active"]
        # Query 7: Planned work orders needing release/stock check
        planned_wo_rows = list(
            wo_qs.filter(status=WorkOrderStatus.PLANNED)
            .order_by("created_at")
            .values("id", "work_order_number", "product__sku")[:3]
        )

    # Query 8 & 9: Pending approvals (submitted PRs + submitted manual journals if finance)
    pending_approvals_count = None
    submitted_pr_rows: list[dict] = []
    if role in REQUISITION_READ_ROLES or role in FINANCE_READ_ROLES:
        pr_submitted_count = 0
        if role in REQUISITION_READ_ROLES:
            pr_qs = PurchaseRequisition.objects.filter(
                company_code=company,
                status=PurchaseRequisitionStatus.SUBMITTED,
            )
            pr_submitted_count = pr_qs.count()
            submitted_pr_rows = list(
                pr_qs.order_by("created_at").values("id", "requisition_number", "reason")[:3]
            )
        je_submitted_count = 0
        if role in FINANCE_READ_ROLES:
            je_submitted_count = JournalEntry.objects.filter(
                company_code=company,
                is_manual=True,
                status=JournalEntryStatus.SUBMITTED,
            ).count()
        pending_approvals_count = pr_submitted_count + je_submitted_count

    # Query 10 & 11: Receivables, invoiced count & overdue invoices
    receivables_total = None
    overdue_receivables_total = None
    overdue_invoices_count = None
    invoiced_count = None
    overdue_inv_rows: list[dict] = []
    if role in FINANCE_READ_ROLES:
        inv_qs = Invoice.objects.filter(company_code=company)
        open_statuses = [InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID]
        inv_agg = inv_qs.aggregate(
            invoiced=Coalesce(
                Count(
                    Case(When(~Q(status=InvoiceStatus.VOID), then=1), output_field=IntegerField())
                ),
                0,
            ),
            receivables=Coalesce(
                Sum(
                    Case(
                        When(
                            status__in=open_statuses,
                            then=F("total_amount") - F("amount_paid"),
                        ),
                        default=Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    )
                ),
                Decimal("0.00"),
            ),
            overdue_total=Coalesce(
                Sum(
                    Case(
                        When(
                            Q(status__in=open_statuses) & Q(due_date__lt=today),
                            then=F("total_amount") - F("amount_paid"),
                        ),
                        default=Decimal("0.00"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    )
                ),
                Decimal("0.00"),
            ),
            overdue_cnt=Coalesce(
                Count(
                    Case(
                        When(Q(status__in=open_statuses) & Q(due_date__lt=today), then=1),
                        output_field=IntegerField(),
                    )
                ),
                0,
            ),
        )
        invoiced_count = inv_agg["invoiced"]
        receivables_total = inv_agg["receivables"]
        overdue_receivables_total = inv_agg["overdue_total"]
        overdue_invoices_count = inv_agg["overdue_cnt"]
        overdue_inv_rows = list(
            inv_qs.filter(status__in=open_statuses, due_date__lt=today)
            .order_by("due_date")
            .values("id", "invoice_number", "total_amount", "amount_paid", "due_date")[:3]
        )

    needs_attention: list[dict] = []
    for pr in submitted_pr_rows:
        needs_attention.append(
            {
                "document_number": pr["requisition_number"],
                "entity_id": pr["id"],
                "issue": pr["reason"][:80] or "Requisition awaiting approval",
                "status_label": "Awaiting approval",
                "severity": "info",
                "route": f"/procurement/requisitions/{pr['id']}",
            }
        )
    for so in ready_dispatch_rows:
        needs_attention.append(
            {
                "document_number": so["order_number"],
                "entity_id": so["id"],
                "issue": so["customer__name"][:80],
                "status_label": "Ready to dispatch",
                "severity": "success",
                "route": f"/sales/orders/{so['id']}",
            }
        )
    for wo in planned_wo_rows:
        needs_attention.append(
            {
                "document_number": wo["work_order_number"],
                "entity_id": wo["id"],
                "issue": f"Planned: {wo['product__sku']}",
                "status_label": "Planned",
                "severity": "warning",
                "route": f"/manufacturing/work-orders/{wo['id']}",
            }
        )
    for inv in overdue_inv_rows:
        days_over = (today - inv["due_date"]).days
        bal = inv["total_amount"] - inv["amount_paid"]
        needs_attention.append(
            {
                "document_number": inv["invoice_number"],
                "entity_id": inv["id"],
                "issue": f"${bal:,.2f}, {days_over} days",
                "status_label": "Overdue",
                "severity": "danger",
                "route": f"/finance/invoices/{inv['id']}",
            }
        )
    for low in low_stock_rows[:3]:
        if len(needs_attention) >= 10:
            break
        needs_attention.append(
            {
                "document_number": low["product__sku"],
                "entity_id": low["id"],
                "issue": f"Available {low['available']} <= {low['product__reorder_level']}",
                "status_label": "Below reorder",
                "severity": "warning",
                "route": "/inventory/stock",
            }
        )

    return {
        "warehouse_label": warehouse_label,
        "kpis": {
            "open_orders_count": open_orders_count,
            "reserved_orders_count": reserved_orders_count,
            "in_production_count": in_production_count,
            "below_reorder_count": below_reorder_count,
            "below_reorder_summary": below_reorder_summary,
            "pending_approvals_count": pending_approvals_count,
            "receivables_total": receivables_total,
            "overdue_receivables_total": overdue_receivables_total,
            "overdue_invoices_count": overdue_invoices_count,
        },
        "pipeline": {
            "reserved": reserved_orders_count,
            "in_production": in_production_count,
            "dispatched": dispatched_count,
            "invoiced": invoiced_count,
        },
        "valuation_by_type": valuation_by_type,
        "needs_attention": needs_attention[:10],
    }


def search_workspace(*, user, query: str) -> dict:
    """Search across company records, applying each role's object permissions cleanly."""
    term = query.strip()
    company = user.company_code
    role = user.role

    products = [
        {
            "id": p.id,
            "code": p.sku,
            "label": p.name,
            "status": p.product_type,
            "route": "/inventory/stock",
        }
        for p in Product.objects.filter(company_code=company)
        .filter(Q(sku__icontains=term) | Q(name__icontains=term))
        .only("id", "sku", "name", "product_type")
        .order_by("sku")[:MAX_SEARCH_RESULTS_PER_TYPE]
    ]

    sales_orders = []
    if role in SALES_ORDER_READ_ROLES:
        so_qs = (
            SalesOrder.objects.select_related("customer")
            .filter(company_code=company)
            .filter(Q(order_number__icontains=term) | Q(customer__name__icontains=term))
        )
        if role == UserRole.SALES:
            so_qs = so_qs.filter(created_by=user)
        sales_orders = [
            {
                "id": so.id,
                "code": so.order_number,
                "label": so.customer.name,
                "status": so.status,
                "route": f"/sales/orders/{so.id}",
            }
            for so in so_qs.order_by("-created_at")[:MAX_SEARCH_RESULTS_PER_TYPE]
        ]

    requisitions = []
    if role in REQUISITION_READ_ROLES:
        req_qs = (
            PurchaseRequisition.objects.filter(company_code=company)
            .filter(Q(requisition_number__icontains=term) | Q(reason__icontains=term))
            .only("id", "requisition_number", "reason", "status")
            .order_by("-created_at")[:MAX_SEARCH_RESULTS_PER_TYPE]
        )
        requisitions = [
            {
                "id": r.id,
                "code": r.requisition_number,
                "label": r.reason or r.requisition_number,
                "status": r.status,
                "route": f"/procurement/requisitions/{r.id}",
            }
            for r in req_qs
        ]

    purchase_orders = []
    if role in PO_READ_ROLES:
        po_qs = (
            PurchaseOrder.objects.select_related("supplier")
            .filter(company_code=company)
            .filter(Q(po_number__icontains=term) | Q(supplier__name__icontains=term))
            .order_by("-created_at")[:MAX_SEARCH_RESULTS_PER_TYPE]
        )
        purchase_orders = [
            {
                "id": po.id,
                "code": po.po_number,
                "label": po.supplier.name,
                "status": po.status,
                "route": f"/procurement/purchase-orders/{po.id}",
            }
            for po in po_qs
        ]

    work_orders = []
    if role in MANUFACTURING_READ_ROLES:
        wo_qs = (
            WorkOrder.objects.select_related("product")
            .filter(company_code=company)
            .filter(Q(work_order_number__icontains=term) | Q(product__sku__icontains=term))
            .order_by("-created_at")[:MAX_SEARCH_RESULTS_PER_TYPE]
        )
        work_orders = [
            {
                "id": wo.id,
                "code": wo.work_order_number,
                "label": wo.product.sku,
                "status": wo.status,
                "route": f"/manufacturing/work-orders/{wo.id}",
            }
            for wo in wo_qs
        ]

    invoices = []
    if role in FINANCE_READ_ROLES:
        inv_qs = (
            Invoice.objects.select_related("customer")
            .filter(company_code=company)
            .filter(Q(invoice_number__icontains=term) | Q(customer__name__icontains=term))
            .order_by("-issue_date", "-created_at")[:MAX_SEARCH_RESULTS_PER_TYPE]
        )
        invoices = [
            {
                "id": inv.id,
                "code": inv.invoice_number,
                "label": inv.customer.name,
                "status": inv.status,
                "route": f"/finance/invoices/{inv.id}",
            }
            for inv in inv_qs
        ]

    return {
        "query": term,
        "products": products,
        "sales_orders": sales_orders,
        "requisitions": requisitions,
        "purchase_orders": purchase_orders,
        "work_orders": work_orders,
        "invoices": invoices,
    }
