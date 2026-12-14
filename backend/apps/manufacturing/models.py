"""Manufacturing models: BOM, BOMLine, WorkOrder, WorkOrderComponent, ProductionRecord."""
from decimal import Decimal
import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class WorkOrderStatus(models.TextChoices):
    """Explicit lifecycle states for a manufacturing work order."""

    PLANNED = "planned", "Planned"
    RELEASED = "released", "Released"
    IN_PROGRESS = "in_progress", "In Progress"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class BillOfMaterials(models.Model):
    """Versioned Bill of Materials with at most one active version per product."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    product = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="boms",
    )
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_boms",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product__sku", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "product", "version"],
                name="mfg_unique_bom_product_version",
            ),
            models.UniqueConstraint(
                fields=["company_code", "product"],
                condition=Q(is_active=True),
                name="mfg_one_active_bom_per_product",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="mfg_bom_version_gte_1",
            ),
        ]

    def __str__(self) -> str:
        return f"BOM {self.product.sku} v{self.version}"


class BOMLine(models.Model):
    """Component line in a Bill of Materials."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    bom = models.ForeignKey(
        BillOfMaterials,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    component = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="used_in_bom_lines",
    )
    quantity_per_unit = models.DecimalField(max_digits=14, decimal_places=4)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["bom", "component"],
                name="mfg_unique_component_per_bom",
            ),
            models.CheckConstraint(
                condition=Q(quantity_per_unit__gt=0),
                name="mfg_bom_line_qty_gt_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.bom} -> {self.component.sku} x {self.quantity_per_unit}"


class WorkOrder(models.Model):
    """Production work order transforming BOM components into finished goods."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    work_order_number = models.CharField(max_length=32)
    product = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="work_orders",
    )
    bom = models.ForeignKey(
        BillOfMaterials,
        on_delete=models.PROTECT,
        related_name="work_orders",
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="work_orders",
    )
    sales_order = models.ForeignKey(
        "sales.SalesOrder",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="work_orders",
    )
    status = models.CharField(
        max_length=24,
        choices=WorkOrderStatus.choices,
        default=WorkOrderStatus.PLANNED,
        db_index=True,
    )
    quantity_planned = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_produced = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    currency = models.CharField(max_length=3, default="USD")
    estimated_unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    actual_unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    total_consumed_cost = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_work_orders",
    )
    released_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company_code", "status", "created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "work_order_number"],
                name="mfg_unique_wo_number",
            ),
            models.CheckConstraint(
                condition=Q(status__in=WorkOrderStatus.values),
                name="mfg_wo_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(quantity_planned__gt=0),
                name="mfg_wo_planned_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(quantity_produced__gte=0),
                name="mfg_wo_produced_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(quantity_produced__lte=F("quantity_planned")),
                name="mfg_wo_never_over_produce",
            ),
            models.CheckConstraint(
                condition=(
                    Q(estimated_unit_cost__gte=0)
                    & Q(actual_unit_cost__gte=0)
                    & Q(total_consumed_cost__gte=0)
                ),
                name="mfg_wo_costs_gte_0",
            ),
        ]

    @property
    def quantity_remaining(self) -> Decimal:
        return self.quantity_planned - self.quantity_produced

    def __str__(self) -> str:
        return f"{self.work_order_number} ({self.status})"


class WorkOrderComponent(models.Model):
    """Snapshotted BOM component requirements, reservations, and unit costs on a WorkOrder."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    work_order = models.ForeignKey(
        WorkOrder,
        on_delete=models.CASCADE,
        related_name="components",
    )
    component = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="work_order_components",
    )
    quantity_per_unit = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_required = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_reserved = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    quantity_consumed = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    unit_cost_snapshot = models.DecimalField(max_digits=14, decimal_places=4)
    currency = models.CharField(max_length=3, default="USD")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["work_order", "component"],
                name="mfg_unique_component_per_wo",
            ),
            models.CheckConstraint(
                condition=Q(quantity_per_unit__gt=0) & Q(quantity_required__gt=0),
                name="mfg_woc_req_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(quantity_reserved__gte=0) & Q(quantity_consumed__gte=0),
                name="mfg_woc_nonneg",
            ),
            models.CheckConstraint(
                condition=Q(quantity_consumed__lte=F("quantity_required")),
                name="mfg_woc_consumed_lte_req",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.work_order.work_order_number} - {self.component.sku}"


class ProductionRecord(models.Model):
    """Idempotent partial or full production output record for a WorkOrder."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    work_order = models.ForeignKey(
        WorkOrder,
        on_delete=models.PROTECT,
        related_name="production_records",
    )
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    quantity_produced = models.DecimalField(max_digits=14, decimal_places=4)
    consumed_cost = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    unit_cost_computed = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="production_records",
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "work_order", "idempotency_key"],
                name="mfg_unique_prod_record_idempotency",
            ),
            models.CheckConstraint(
                condition=Q(quantity_produced__gt=0),
                name="mfg_prod_record_qty_gt_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.work_order.work_order_number} +{self.quantity_produced}"
