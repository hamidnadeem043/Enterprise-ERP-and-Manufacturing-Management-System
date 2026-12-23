"""Read-only query helpers for BOMs, work orders, and production records."""
from django.db.models import Q, QuerySet

from apps.manufacturing.models import BillOfMaterials, ProductionRecord, WorkOrder


def list_boms(
    *, company_code: str, product_id=None, active_only: bool = False
) -> QuerySet[BillOfMaterials]:
    """Return BOMs scoped to the caller's company."""
    qs = (
        BillOfMaterials.objects.select_related("product", "created_by")
        .prefetch_related("lines__component")
        .filter(company_code=company_code)
        .order_by("product__sku", "-version")
    )
    if product_id:
        qs = qs.filter(product_id=product_id)
    if active_only:
        qs = qs.filter(is_active=True)
    return qs


def list_work_orders(
    *, company_code: str, status: str | None = None, search: str | None = None
) -> QuerySet[WorkOrder]:
    """Return work orders scoped to the caller's company."""
    qs = (
        WorkOrder.objects.select_related("product", "bom", "warehouse", "sales_order", "created_by")
        .prefetch_related("components__component")
        .filter(company_code=company_code)
        .order_by("-created_at")
    )
    if status:
        qs = qs.filter(status=status)
    term = (search or "").strip()
    if term:
        qs = qs.filter(Q(work_order_number__icontains=term) | Q(product__sku__icontains=term))
    return qs


def list_production_records(*, company_code: str, work_order_id=None) -> QuerySet[ProductionRecord]:
    """Return production records scoped to the caller's company."""
    qs = (
        ProductionRecord.objects.select_related("work_order", "recorded_by")
        .filter(company_code=company_code)
        .order_by("-created_at")
    )
    if work_order_id:
        qs = qs.filter(work_order_id=work_order_id)
    return qs
