"""Read-only query helpers for inventory catalog, balances, and ledger derivation."""
from decimal import Decimal

from django.db.models import F, QuerySet, Sum
from django.db.models.functions import Coalesce

from apps.inventory.models import InventoryTransaction, Product, StockBalance, Warehouse


def list_warehouses(*, company_code: str) -> QuerySet[Warehouse]:
    """Return warehouses scoped to the caller's company."""
    return Warehouse.objects.filter(company_code=company_code).order_by("code")


def list_products(*, company_code: str, product_type: str | None = None) -> QuerySet[Product]:
    """Return products scoped to the caller's company."""
    qs = Product.objects.filter(company_code=company_code).order_by("sku")
    if product_type:
        qs = qs.filter(product_type=product_type)
    return qs


def list_stock_balances(
    *,
    company_code: str,
    product_id=None,
    warehouse_id=None,
) -> QuerySet[StockBalance]:
    """Return stock summary balances scoped to the caller's company."""
    qs = (
        StockBalance.objects.select_related("product", "warehouse")
        .filter(company_code=company_code)
        .order_by("product__sku", "warehouse__code")
    )
    if product_id:
        qs = qs.filter(product_id=product_id)
    if warehouse_id:
        qs = qs.filter(warehouse_id=warehouse_id)
    return qs


def list_inventory_transactions(
    *,
    company_code: str,
    product_id=None,
    warehouse_id=None,
    transaction_type: str | None = None,
) -> QuerySet[InventoryTransaction]:
    """Return append-only inventory ledger entries scoped to the caller's company."""
    qs = (
        InventoryTransaction.objects.select_related("product", "warehouse", "created_by")
        .filter(company_code=company_code)
        .order_by("-created_at")
    )
    if product_id:
        qs = qs.filter(product_id=product_id)
    if warehouse_id:
        qs = qs.filter(warehouse_id=warehouse_id)
    if transaction_type:
        qs = qs.filter(transaction_type=transaction_type)
    return qs


def derive_stock_from_ledger(*, company_code: str, product_id, warehouse_id) -> dict[str, Decimal]:
    """Compute on_hand, reserved, and available directly by summing InventoryTransaction rows."""
    agg = InventoryTransaction.objects.filter(
        company_code=company_code,
        product_id=product_id,
        warehouse_id=warehouse_id,
    ).aggregate(
        on_hand=Coalesce(Sum("quantity_delta"), Decimal("0.0000")),
        reserved=Coalesce(Sum("reserved_delta"), Decimal("0.0000")),
    )
    on_hand = agg["on_hand"]
    reserved = agg["reserved"]
    return {
        "quantity_on_hand": on_hand,
        "quantity_reserved": reserved,
        "quantity_available": on_hand - reserved,
    }


def list_below_reorder_level(*, company_code: str) -> QuerySet[StockBalance]:
    """Return balances where available stock is at or below product reorder_level."""
    return (
        StockBalance.objects.select_related("product", "warehouse")
        .filter(company_code=company_code)
        .annotate(available=F("quantity_on_hand") - F("quantity_reserved"))
        .filter(available__lte=F("product__reorder_level"))
        .order_by("product__sku")
    )
