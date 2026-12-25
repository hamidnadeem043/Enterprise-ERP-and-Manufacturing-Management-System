"""Sales domain models: Customer, SalesOrder, SalesOrderLine, and IdempotencyRecord."""
from decimal import Decimal
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class SalesOrderStatus(models.TextChoices):
    """Explicit lifecycle states for a sales order."""

    DRAFT = "draft", "Draft"
    RESERVED = "reserved", "Reserved"
    DISPATCHED = "dispatched", "Dispatched"
    CANCELLED = "cancelled", "Cancelled"


class SalesOrderPriority(models.TextChoices):
    """Optional fulfillment priority (added via expand-and-contract migration)."""

    STANDARD = "standard", "Standard"
    EXPEDITED = "expedited", "Expedited"


class Customer(models.Model):
    """B2B/retail customer scoped to a company."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=32, blank=True, default="")
    billing_address = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_customers",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "code"],
                name="sales_unique_customer_code",
            ),
            models.CheckConstraint(
                condition=~Q(code=""),
                name="sales_customer_nonempty_code",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.name}"


class SalesOrder(models.Model):
    """Customer sales order with explicit state transitions and Decimal totals."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    order_number = models.CharField(max_length=32)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="sales_orders",
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="sales_orders",
    )
    status = models.CharField(
        max_length=24,
        choices=SalesOrderStatus.choices,
        default=SalesOrderStatus.DRAFT,
        db_index=True,
    )
    priority = models.CharField(
        max_length=16,
        choices=SalesOrderPriority.choices,
        default=SalesOrderPriority.STANDARD,
    )
    currency = models.CharField(max_length=3, default="USD")
    subtotal_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    tax_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    total_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sales_orders",
    )
    reserved_at = models.DateTimeField(null=True, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company_code", "status", "created_at"]),
            models.Index(fields=["company_code", "created_by", "created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "order_number"],
                name="sales_unique_order_number",
            ),
            models.CheckConstraint(
                condition=Q(status__in=SalesOrderStatus.values),
                name="sales_order_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(priority__in=SalesOrderPriority.values),
                name="sales_order_valid_priority",
            ),
            models.CheckConstraint(
                condition=Q(subtotal_amount__gte=0),
                name="sales_order_subtotal_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(tax_amount__gte=0),
                name="sales_order_tax_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name="sales_order_total_gte_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.order_number} ({self.status})"


class SalesOrderLine(models.Model):
    """Order line storing immutable snapshot of unit price and currency at order time."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(
        SalesOrder,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    product = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="sales_order_lines",
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    unit_price_snapshot = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "product"],
                name="sales_unique_product_per_order",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="sales_line_qty_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(unit_price_snapshot__gte=0),
                name="sales_line_price_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(line_total__gte=0),
                name="sales_line_total_gte_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.order.order_number} - {self.product.sku} x {self.quantity}"


class IdempotencyRecord(models.Model):
    """Per-user idempotency key store preventing duplicate order creation on retries."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sales_idempotency_records",
    )
    endpoint = models.CharField(max_length=128)
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    order_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "endpoint", "idempotency_key"],
                name="sales_unique_idempotency_key_per_user",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.endpoint}:{self.idempotency_key}"
