"""Inventory models: Warehouse, Product, StockBalance summary, and append-only ledger."""
from decimal import Decimal
import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class LedgerImmutabilityError(PermissionError):
    """Raised when attempting to modify or delete an append-only InventoryTransaction."""


class ImmutableLedgerQuerySet(models.QuerySet):
    """Block bulk ORM updates and deletes on InventoryTransaction."""

    def update(self, **kwargs):
        raise LedgerImmutabilityError(
            "InventoryTransaction ledger rows are append-only and cannot be updated."
        )

    def delete(self):
        raise LedgerImmutabilityError(
            "InventoryTransaction ledger rows are append-only and cannot be deleted."
        )


class InventoryTransactionManager(models.Manager.from_queryset(ImmutableLedgerQuerySet)):
    """Manager enforcing append-only stock ledger semantics."""


class ProductType(models.TextChoices):
    """Manufacturing & ERP product classifications."""

    RAW_MATERIAL = "raw_material", "Raw Material"
    COMPONENT = "component", "Component"
    FINISHED_GOOD = "finished_good", "Finished Good"


class TransactionType(models.TextChoices):
    """Append-only inventory ledger movement types."""

    RECEIPT = "receipt", "Receipt"
    RESERVE = "reserve", "Reserve"
    RELEASE = "release", "Release Reservation"
    ISSUE = "issue", "Issue"
    ISSUE_RESERVED = "issue_reserved", "Issue Reserved"
    ADJUSTMENT = "adjustment", "Adjustment"


class Warehouse(models.Model):
    """Physical storage location scoped to a company."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=150)
    location = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "code"],
                name="inventory_unique_warehouse_code",
            ),
            models.CheckConstraint(
                condition=~Q(code=""),
                name="inventory_warehouse_nonempty_code",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.name}"


class Product(models.Model):
    """Catalog item (raw material, component, or finished good) using Decimal money/qty."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    sku = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    product_type = models.CharField(
        max_length=32,
        choices=ProductType.choices,
        db_index=True,
    )
    unit_of_measure = models.CharField(max_length=16, default="EA")
    unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    currency = models.CharField(max_length=3, default="USD")
    reorder_level = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sku"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "sku"],
                name="inventory_unique_product_sku",
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name="inventory_product_unit_cost_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0),
                name="inventory_product_unit_price_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(reorder_level__gte=0),
                name="inventory_product_reorder_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(product_type__in=ProductType.values),
                name="inventory_product_valid_type",
            ),
            models.CheckConstraint(
                condition=~Q(sku=""),
                name="inventory_product_nonempty_sku",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sku} - {self.name}"


class StockBalance(models.Model):
    """Consistent materialized summary per (company, product, warehouse)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="stock_balances",
    )
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        related_name="stock_balances",
    )
    quantity_on_hand = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    quantity_reserved = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    average_unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    inventory_value = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product__sku", "warehouse__code"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "product", "warehouse"],
                name="inventory_unique_stock_balance",
            ),
            models.CheckConstraint(
                condition=Q(quantity_on_hand__gte=0),
                name="inventory_stock_on_hand_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(quantity_reserved__gte=0),
                name="inventory_stock_reserved_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(quantity_on_hand__gte=F("quantity_reserved")),
                name="inventory_stock_available_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(average_unit_cost__gte=0),
                name="inventory_stock_avg_cost_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(inventory_value__gte=0),
                name="inventory_stock_value_non_negative",
            ),
        ]

    @property
    def quantity_available(self) -> Decimal:
        """Unreserved stock available for new orders or issues."""
        return self.quantity_on_hand - self.quantity_reserved

    def __str__(self) -> str:
        return f"{self.product.sku}@{self.warehouse.code}: on_hand={self.quantity_on_hand}"


class InventoryTransaction(models.Model):
    """Append-only inventory ledger; stock quantities are derived from its deltas."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="ledger_transactions",
    )
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        related_name="ledger_transactions",
    )
    transaction_type = models.CharField(
        max_length=32,
        choices=TransactionType.choices,
        db_index=True,
    )
    quantity_delta = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    reserved_delta = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    total_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    currency = models.CharField(max_length=3, default="USD")
    reference_type = models.CharField(max_length=64, blank=True, default="")
    reference_id = models.CharField(max_length=64, blank=True, default="")
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inventory_transactions",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = InventoryTransactionManager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company_code", "product", "warehouse", "created_at"]),
            models.Index(fields=["reference_type", "reference_id"]),
            models.Index(
                fields=["company_code", "quantity_delta", "total_cost"],
                name="inv_tx_valuation_cov_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(transaction_type__in=TransactionType.values),
                name="inventory_tx_valid_type",
            ),
            models.CheckConstraint(
                condition=~(Q(quantity_delta=0) & Q(reserved_delta=0)),
                name="inventory_tx_nonzero_delta",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise LedgerImmutabilityError(
                "InventoryTransaction ledger rows are append-only and cannot be updated."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise LedgerImmutabilityError(
            "InventoryTransaction ledger rows are append-only and cannot be deleted."
        )

    def __str__(self) -> str:
        return (
            f"{self.transaction_type} {self.product.sku}@{self.warehouse.code} "
            f"(qty={self.quantity_delta}, res={self.reserved_delta})"
        )
