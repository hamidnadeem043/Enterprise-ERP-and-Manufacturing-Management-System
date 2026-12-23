"""Read-only query helpers for inventory catalog, balances, and ledger derivation."""
from decimal import Decimal

from django.db.models import Case, DecimalField, F, Q, QuerySet, Sum, When
from django.db.models.functions import Coalesce

from apps.inventory.models import (
    InventoryTransaction,
    Product,
    ProductType,
    StockBalance,
    Warehouse,
)


def list_warehouses(*, company_code: str) -> QuerySet[Warehouse]:
    """Return warehouses scoped to the caller's company."""
    return Warehouse.objects.filter(company_code=company_code).order_by("code")


def list_products(
    *, company_code: str, product_type: str | None = None, search: str | None = None
) -> QuerySet[Product]:
    """Return products scoped to the caller's company."""
    qs = Product.objects.filter(company_code=company_code).order_by("sku")
    if product_type:
        qs = qs.filter(product_type=product_type)
    term = (search or "").strip()
    if term:
        qs = qs.filter(Q(sku__icontains=term) | Q(name__icontains=term))
    return qs


def list_stock_balances(
    *,
    company_code: str,
    product_id=None,
    warehouse_id=None,
    search: str | None = None,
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
    term = (search or "").strip()
    if term:
        qs = qs.filter(Q(product__sku__icontains=term) | Q(product__name__icontains=term))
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
    """Compute on_hand, reserved, available, and inventory_value from InventoryTransaction."""
    agg = InventoryTransaction.objects.filter(
        company_code=company_code,
        product_id=product_id,
        warehouse_id=warehouse_id,
    ).aggregate(
        on_hand=Coalesce(Sum("quantity_delta"), Decimal("0.0000")),
        reserved=Coalesce(Sum("reserved_delta"), Decimal("0.0000")),
        value=Coalesce(
            Sum(
                Case(
                    When(quantity_delta__gt=0, then=F("total_cost")),
                    When(quantity_delta__lt=0, then=-F("total_cost")),
                    default=Decimal("0.00"),
                    output_field=DecimalField(max_digits=14, decimal_places=2),
                )
            ),
            Decimal("0.00"),
        ),
    )
    on_hand = agg["on_hand"]
    reserved = agg["reserved"]
    return {
        "quantity_on_hand": on_hand,
        "quantity_reserved": reserved,
        "quantity_available": on_hand - reserved,
        "inventory_value": agg["value"],
    }


def get_inventory_valuation_totals(*, company_code: str) -> dict[str, Decimal]:
    """Return StockBalance and InventoryTransaction total values split by product category."""
    raw_agg = StockBalance.objects.filter(
        company_code=company_code,
        product__product_type__in=[ProductType.RAW_MATERIAL, ProductType.COMPONENT],
    ).aggregate(total=Coalesce(Sum("inventory_value"), Decimal("0.00")))
    fg_agg = StockBalance.objects.filter(
        company_code=company_code,
        product__product_type=ProductType.FINISHED_GOOD,
    ).aggregate(total=Coalesce(Sum("inventory_value"), Decimal("0.00")))
    tx_agg = InventoryTransaction.objects.filter(company_code=company_code).aggregate(
        total=Coalesce(
            Sum(
                Case(
                    When(quantity_delta__gt=0, then=F("total_cost")),
                    When(quantity_delta__lt=0, then=-F("total_cost")),
                    default=Decimal("0.00"),
                    output_field=DecimalField(max_digits=14, decimal_places=2),
                )
            ),
            Decimal("0.00"),
        )
    )
    raw_val = raw_agg["total"]
    fg_val = fg_agg["total"]
    return {
        "raw_value": raw_val,
        "finished_goods_value": fg_val,
        "total_value": raw_val + fg_val,
        "ledger_tx_total_value": tx_agg["total"],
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
