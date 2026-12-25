"""DRF input/output serializers for procurement."""
from decimal import Decimal

from rest_framework import serializers

from apps.procurement.models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    Supplier,
)


class SupplierSerializer(serializers.ModelSerializer):
    """Supplier output representation."""

    class Meta:
        model = Supplier
        fields = [
            "id",
            "company_code",
            "code",
            "name",
            "email",
            "phone",
            "payment_terms_days",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class SupplierCreateSerializer(serializers.Serializer):
    """Input validation for supplier creation."""

    code = serializers.CharField(max_length=32, min_length=2, trim_whitespace=True)
    name = serializers.CharField(max_length=200, min_length=2, trim_whitespace=True)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    payment_terms_days = serializers.IntegerField(min_value=0, max_value=365, default=30)


class SupplierUpdateSerializer(serializers.Serializer):
    """Input validation for supplier updates."""

    name = serializers.CharField(max_length=200, min_length=2, required=False, trim_whitespace=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    payment_terms_days = serializers.IntegerField(min_value=0, max_value=365, required=False)
    is_active = serializers.BooleanField(required=False)


class PurchaseRequisitionLineSerializer(serializers.ModelSerializer):
    """Output representation of a requisition line."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = PurchaseRequisitionLine
        fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "quantity",
            "estimated_unit_cost",
        ]
        read_only_fields = fields


class PurchaseRequisitionSerializer(serializers.ModelSerializer):
    """Output representation of a purchase requisition."""

    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    requested_by_username = serializers.CharField(source="requested_by.username", read_only=True)
    reviewed_by_username = serializers.CharField(
        source="reviewed_by.username", read_only=True, default=None, allow_null=True
    )
    lines = PurchaseRequisitionLineSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseRequisition
        fields = [
            "id",
            "company_code",
            "requisition_number",
            "warehouse",
            "warehouse_code",
            "status",
            "reason",
            "notes",
            "source_reference_type",
            "source_reference_id",
            "requested_by",
            "requested_by_username",
            "submitted_at",
            "reviewed_by",
            "reviewed_by_username",
            "reviewed_at",
            "rejection_reason",
            "created_at",
            "updated_at",
            "lines",
        ]
        read_only_fields = fields


class RequisitionLineInputSerializer(serializers.Serializer):
    """Input line for creating a purchase requisition."""

    product_id = serializers.UUIDField()
    quantity = serializers.DecimalField(
        max_digits=14, decimal_places=4, min_value=Decimal("0.0001")
    )


class PurchaseRequisitionCreateSerializer(serializers.Serializer):
    """Input validation for creating a purchase requisition."""

    warehouse_id = serializers.UUIDField()
    reason = serializers.CharField(max_length=255, min_length=2, trim_whitespace=True)
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    lines = RequisitionLineInputSerializer(many=True, min_length=1, max_length=100)

    def validate_lines(self, lines):
        seen = set()
        for item in lines:
            if item["product_id"] in seen:
                raise serializers.ValidationError("Duplicate product_id in requisition lines.")
            seen.add(item["product_id"])
        return lines


class ShortageRequirementSerializer(serializers.Serializer):
    """Input line for shortage requisition proposal."""

    product_id = serializers.UUIDField()
    needed_quantity = serializers.DecimalField(
        max_digits=14, decimal_places=4, min_value=Decimal("0.0001")
    )


class ShortageProposalRequestSerializer(serializers.Serializer):
    """Input payload for proposing a requisition from material shortages."""

    warehouse_id = serializers.UUIDField()
    reason = serializers.CharField(max_length=255, min_length=2, trim_whitespace=True)
    auto_create_draft = serializers.BooleanField(required=False, default=True)
    requirements = ShortageRequirementSerializer(many=True, min_length=1, max_length=100)


class ShortageProposalResponseSerializer(serializers.Serializer):
    """Output of shortage requisition proposal."""

    shortages = serializers.ListField(child=serializers.DictField())
    requisition = PurchaseRequisitionSerializer(allow_null=True)


class RequisitionRejectSerializer(serializers.Serializer):
    """Rejection reason input."""

    reason = serializers.CharField(max_length=255, min_length=3, trim_whitespace=True)


class RequisitionConvertSerializer(serializers.Serializer):
    """Convert an approved requisition into a draft PO for a supplier."""

    supplier_id = serializers.UUIDField()
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class PurchaseOrderLineSerializer(serializers.ModelSerializer):
    """Output representation of a PO line with snapshotted cost and currency."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    quantity_remaining = serializers.DecimalField(
        max_digits=14, decimal_places=4, read_only=True
    )

    class Meta:
        model = PurchaseOrderLine
        fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "quantity_ordered",
            "quantity_received",
            "quantity_remaining",
            "unit_cost_snapshot",
            "currency",
            "line_total",
        ]
        read_only_fields = fields


class PurchaseOrderSerializer(serializers.ModelSerializer):
    """Output representation of a purchase order."""

    supplier_code = serializers.CharField(source="supplier.code", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    issued_by_username = serializers.CharField(
        source="issued_by.username", read_only=True, default=None, allow_null=True
    )
    lines = PurchaseOrderLineSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = [
            "id",
            "company_code",
            "po_number",
            "supplier",
            "supplier_code",
            "supplier_name",
            "warehouse",
            "warehouse_code",
            "requisition",
            "status",
            "currency",
            "subtotal_amount",
            "tax_amount",
            "total_amount",
            "notes",
            "created_by",
            "created_by_username",
            "issued_by",
            "issued_by_username",
            "issued_at",
            "cancelled_at",
            "created_at",
            "updated_at",
            "lines",
        ]
        read_only_fields = fields


class PurchaseOrderLineInputSerializer(serializers.Serializer):
    """Input line for creating a purchase order."""

    product_id = serializers.UUIDField()
    quantity_ordered = serializers.DecimalField(
        max_digits=14, decimal_places=4, min_value=Decimal("0.0001")
    )
    unit_cost = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0000"),
        required=False,
    )


class PurchaseOrderCreateSerializer(serializers.Serializer):
    """Input validation for creating a purchase order."""

    supplier_id = serializers.UUIDField()
    warehouse_id = serializers.UUIDField()
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    lines = PurchaseOrderLineInputSerializer(many=True, min_length=1, max_length=100)

    def validate_lines(self, lines):
        seen = set()
        for item in lines:
            if item["product_id"] in seen:
                raise serializers.ValidationError("Duplicate product_id in PO lines.")
            seen.add(item["product_id"])
        return lines


class PurchaseOrderCancelSerializer(serializers.Serializer):
    """Optional cancellation reason."""

    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class GoodsReceiptLineSerializer(serializers.ModelSerializer):
    """Output representation of a goods receipt line."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)

    class Meta:
        model = GoodsReceiptLine
        fields = [
            "id",
            "po_line",
            "product",
            "product_sku",
            "quantity_received",
            "unit_cost_snapshot",
            "inventory_transaction_id",
        ]
        read_only_fields = fields


class GoodsReceiptSerializer(serializers.ModelSerializer):
    """Output representation of an idempotent goods receipt."""

    po_number = serializers.CharField(source="purchase_order.po_number", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    received_by_username = serializers.CharField(source="received_by.username", read_only=True)
    lines = GoodsReceiptLineSerializer(many=True, read_only=True)

    class Meta:
        model = GoodsReceipt
        fields = [
            "id",
            "company_code",
            "receipt_number",
            "purchase_order",
            "po_number",
            "warehouse",
            "warehouse_code",
            "received_by",
            "received_by_username",
            "notes",
            "created_at",
            "lines",
        ]
        read_only_fields = fields


class GoodsReceiptLineInputSerializer(serializers.Serializer):
    """Input line for receiving goods against a PO line."""

    po_line_id = serializers.UUIDField()
    quantity_received = serializers.DecimalField(
        max_digits=14, decimal_places=4, min_value=Decimal("0.0001")
    )


class GoodsReceiptCreateSerializer(serializers.Serializer):
    """Input validation for recording a partial or full goods receipt."""

    receipt_number = serializers.CharField(
        max_length=64, min_length=2, required=False, trim_whitespace=True
    )
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    lines = GoodsReceiptLineInputSerializer(many=True, min_length=1, max_length=100)

    def validate_lines(self, lines):
        seen = set()
        for item in lines:
            if item["po_line_id"] in seen:
                raise serializers.ValidationError("Duplicate po_line_id in goods receipt lines.")
            seen.add(item["po_line_id"])
        return lines
