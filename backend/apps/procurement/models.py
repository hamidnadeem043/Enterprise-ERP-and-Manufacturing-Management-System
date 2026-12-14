"""Procurement models: Supplier, PurchaseRequisition, PurchaseOrder, and GoodsReceipt."""
from decimal import Decimal
import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class PurchaseRequisitionStatus(models.TextChoices):
    """Lifecycle states for an internal purchase requisition."""

    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    CONVERTED = "converted", "Converted"


class PurchaseOrderStatus(models.TextChoices):
    """Lifecycle states for an external supplier purchase order."""

    DRAFT = "draft", "Draft"
    ISSUED = "issued", "Issued"
    PARTIALLY_RECEIVED = "partially_received", "Partially Received"
    RECEIVED = "received", "Received"
    CANCELLED = "cancelled", "Cancelled"


class Supplier(models.Model):
    """Approved vendor scoped to a company."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True, default="")
    phone = models.CharField(max_length=32, blank=True, default="")
    payment_terms_days = models.PositiveIntegerField(default=30)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_suppliers",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "code"],
                name="procurement_unique_supplier_code",
            ),
            models.CheckConstraint(
                condition=~Q(code=""),
                name="procurement_supplier_nonempty_code",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.name}"


class PurchaseRequisition(models.Model):
    """Internal material purchase request with separation-of-duties approval."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    requisition_number = models.CharField(max_length=32)
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="purchase_requisitions",
    )
    status = models.CharField(
        max_length=24,
        choices=PurchaseRequisitionStatus.choices,
        default=PurchaseRequisitionStatus.DRAFT,
        db_index=True,
    )
    reason = models.CharField(max_length=255)
    notes = models.CharField(max_length=255, blank=True, default="")
    source_reference_type = models.CharField(max_length=64, blank=True, default="")
    source_reference_id = models.CharField(max_length=64, blank=True, default="")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="requested_requisitions",
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_requisitions",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company_code", "status", "created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "requisition_number"],
                name="procurement_unique_requisition_number",
            ),
            models.CheckConstraint(
                condition=Q(status__in=PurchaseRequisitionStatus.values),
                name="procurement_req_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(reviewed_by__isnull=True) | ~Q(reviewed_by=F("requested_by")),
                name="procurement_req_separation_of_duties",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.requisition_number} ({self.status})"


class PurchaseRequisitionLine(models.Model):
    """Line item inside a PurchaseRequisition."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requisition = models.ForeignKey(
        PurchaseRequisition,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    product = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="requisition_lines",
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    estimated_unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["requisition", "product"],
                name="procurement_unique_product_per_requisition",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="procurement_req_line_qty_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(estimated_unit_cost__gte=0),
                name="procurement_req_line_cost_gte_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.requisition.requisition_number} - {self.product.sku} x {self.quantity}"


class PurchaseOrder(models.Model):
    """Supplier purchase order with Decimal totals and separation of duties on issue."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    po_number = models.CharField(max_length=32)
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="purchase_orders",
    )
    requisition = models.ForeignKey(
        PurchaseRequisition,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchase_orders",
    )
    status = models.CharField(
        max_length=24,
        choices=PurchaseOrderStatus.choices,
        default=PurchaseOrderStatus.DRAFT,
        db_index=True,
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
        related_name="created_purchase_orders",
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="issued_purchase_orders",
    )
    issued_at = models.DateTimeField(null=True, blank=True)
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
                fields=["company_code", "po_number"],
                name="procurement_unique_po_number",
            ),
            models.CheckConstraint(
                condition=Q(status__in=PurchaseOrderStatus.values),
                name="procurement_po_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(subtotal_amount__gte=0),
                name="procurement_po_subtotal_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(tax_amount__gte=0),
                name="procurement_po_tax_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name="procurement_po_total_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(issued_by__isnull=True) | ~Q(issued_by=F("created_by")),
                name="procurement_po_separation_of_duties",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.po_number} ({self.status})"


class PurchaseOrderLine(models.Model):
    """PO line storing snapshotted unit cost, currency, and received tracking."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    purchase_order = models.ForeignKey(
        PurchaseOrder,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    product = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="purchase_order_lines",
    )
    quantity_ordered = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_received = models.DecimalField(
        max_digits=14,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    unit_cost_snapshot = models.DecimalField(max_digits=14, decimal_places=4)
    currency = models.CharField(max_length=3, default="USD")
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["purchase_order", "product"],
                name="procurement_unique_product_per_po",
            ),
            models.CheckConstraint(
                condition=Q(quantity_ordered__gt=0),
                name="procurement_po_line_ordered_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(quantity_received__gte=0),
                name="procurement_po_line_received_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(quantity_received__lte=F("quantity_ordered")),
                name="procurement_po_line_never_over_received",
            ),
            models.CheckConstraint(
                condition=Q(unit_cost_snapshot__gte=0),
                name="procurement_po_line_cost_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(line_total__gte=0),
                name="procurement_po_line_total_gte_0",
            ),
        ]

    @property
    def quantity_remaining(self) -> Decimal:
        return self.quantity_ordered - self.quantity_received

    def __str__(self) -> str:
        return f"{self.purchase_order.po_number} - {self.product.sku}"


class GoodsReceipt(models.Model):
    """Idempotent goods receipt record linked to a PurchaseOrder."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    receipt_number = models.CharField(max_length=64)
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    purchase_order = models.ForeignKey(
        PurchaseOrder,
        on_delete=models.PROTECT,
        related_name="receipts",
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="goods_receipts",
    )
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="goods_receipts",
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "receipt_number"],
                name="procurement_unique_receipt_number",
            ),
            models.UniqueConstraint(
                fields=["company_code", "purchase_order", "idempotency_key"],
                name="procurement_unique_receipt_idempotency_key",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.receipt_number} ({self.purchase_order.po_number})"


class GoodsReceiptLine(models.Model):
    """Line item of a GoodsReceipt linked to the PO line and inventory ledger tx."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    goods_receipt = models.ForeignKey(
        GoodsReceipt,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    po_line = models.ForeignKey(
        PurchaseOrderLine,
        on_delete=models.PROTECT,
        related_name="receipt_lines",
    )
    product = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="goods_receipt_lines",
    )
    quantity_received = models.DecimalField(max_digits=14, decimal_places=4)
    unit_cost_snapshot = models.DecimalField(max_digits=14, decimal_places=4)
    inventory_transaction_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["goods_receipt", "po_line"],
                name="procurement_unique_po_line_per_receipt",
            ),
            models.CheckConstraint(
                condition=Q(quantity_received__gt=0),
                name="procurement_gr_line_qty_gt_0",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.goods_receipt.receipt_number} - "
            f"{self.product.sku} x {self.quantity_received}"
        )
