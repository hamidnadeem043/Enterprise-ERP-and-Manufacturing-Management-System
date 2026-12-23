"""Read-only query helpers for suppliers, requisitions, POs, and goods receipts."""
from django.db.models import Q, QuerySet

from apps.procurement.models import (
    GoodsReceipt,
    PurchaseOrder,
    PurchaseRequisition,
    Supplier,
)


def list_suppliers(*, company_code: str) -> QuerySet[Supplier]:
    """Return suppliers scoped to the caller's company."""
    return Supplier.objects.filter(company_code=company_code).order_by("code")


def list_requisitions(
    *,
    company_code: str,
    status: str | None = None,
    search: str | None = None,
) -> QuerySet[PurchaseRequisition]:
    """Return purchase requisitions scoped to the caller's company."""
    qs = (
        PurchaseRequisition.objects.select_related("warehouse", "requested_by", "reviewed_by")
        .prefetch_related("lines__product")
        .filter(company_code=company_code)
        .order_by("-created_at")
    )
    if status:
        qs = qs.filter(status=status)
    term = (search or "").strip()
    if term:
        qs = qs.filter(Q(requisition_number__icontains=term) | Q(reason__icontains=term))
    return qs


def list_purchase_orders(
    *,
    company_code: str,
    status: str | None = None,
    search: str | None = None,
) -> QuerySet[PurchaseOrder]:
    """Return purchase orders scoped to the caller's company."""
    qs = (
        PurchaseOrder.objects.select_related(
            "supplier", "warehouse", "requisition", "created_by", "issued_by"
        )
        .prefetch_related("lines__product")
        .filter(company_code=company_code)
        .order_by("-created_at")
    )
    if status:
        qs = qs.filter(status=status)
    term = (search or "").strip()
    if term:
        qs = qs.filter(Q(po_number__icontains=term) | Q(supplier__name__icontains=term))
    return qs


def list_goods_receipts(
    *,
    company_code: str,
    purchase_order_id=None,
) -> QuerySet[GoodsReceipt]:
    """Return goods receipts scoped to the caller's company."""
    qs = (
        GoodsReceipt.objects.select_related("purchase_order", "warehouse", "received_by")
        .prefetch_related("lines__product", "lines__po_line")
        .filter(company_code=company_code)
        .order_by("-created_at")
    )
    if purchase_order_id:
        qs = qs.filter(purchase_order_id=purchase_order_id)
    return qs
