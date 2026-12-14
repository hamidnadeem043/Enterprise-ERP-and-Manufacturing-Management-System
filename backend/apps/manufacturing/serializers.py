"""DRF input/output serializers for BOMs, work orders, and production records."""
from decimal import Decimal

from rest_framework import serializers

from apps.manufacturing.models import (
    BOMLine,
    BillOfMaterials,
    ProductionRecord,
    WorkOrder,
    WorkOrderComponent,
)


class BOMLineSerializer(serializers.ModelSerializer):
    """Output serializer for a BOM component line."""

    component_sku = serializers.CharField(source="component.sku", read_only=True)
    component_name = serializers.CharField(source="component.name", read_only=True)
    component_unit_cost = serializers.DecimalField(
        source="component.unit_cost", max_digits=14, decimal_places=4, read_only=True
    )

    class Meta:
        model = BOMLine
        fields = [
            "id",
            "component",
            "component_sku",
            "component_name",
            "component_unit_cost",
            "quantity_per_unit",
        ]
        read_only_fields = fields


class BillOfMaterialsSerializer(serializers.ModelSerializer):
    """Output serializer for a versioned BOM."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    lines = BOMLineSerializer(many=True, read_only=True)

    class Meta:
        model = BillOfMaterials
        fields = [
            "id",
            "company_code",
            "product",
            "product_sku",
            "product_name",
            "version",
            "is_active",
            "notes",
            "created_by",
            "created_at",
            "updated_at",
            "lines",
        ]
        read_only_fields = fields


class BOMLineInputSerializer(serializers.Serializer):
    """Input component line for creating a BOM."""

    component_id = serializers.UUIDField()
    quantity_per_unit = serializers.DecimalField(
        max_digits=14, decimal_places=4, min_value=Decimal("0.0001")
    )


class BillOfMaterialsCreateSerializer(serializers.Serializer):
    """Input validation for creating a BOM version."""

    product_id = serializers.UUIDField()
    activate = serializers.BooleanField(required=False, default=True)
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    lines = BOMLineInputSerializer(many=True, min_length=1, max_length=100)

    def validate_lines(self, lines):
        seen = set()
        for line in lines:
            if line["component_id"] in seen:
                raise serializers.ValidationError("Duplicate component_id in BOM lines.")
            seen.add(line["component_id"])
        return lines


class BOMExplodeQuerySerializer(serializers.Serializer):
    """Query parameter validation for BOM explosion."""

    quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0001"),
        default=Decimal("1.0000"),
    )


class BOMExplodeResponseSerializer(serializers.Serializer):
    """Exploded multi-level raw-material requirements."""

    product_id = serializers.UUIDField()
    product_sku = serializers.CharField()
    bom_version = serializers.IntegerField()
    quantity = serializers.CharField()
    estimated_total_cost = serializers.CharField()
    raw_materials = serializers.ListField(child=serializers.DictField())


class WorkOrderComponentSerializer(serializers.ModelSerializer):
    """Output serializer for snapshotted work order components."""

    component_sku = serializers.CharField(source="component.sku", read_only=True)
    component_name = serializers.CharField(source="component.name", read_only=True)

    class Meta:
        model = WorkOrderComponent
        fields = [
            "id",
            "component",
            "component_sku",
            "component_name",
            "quantity_per_unit",
            "quantity_required",
            "quantity_reserved",
            "quantity_consumed",
            "unit_cost_snapshot",
            "currency",
        ]
        read_only_fields = fields


class WorkOrderSerializer(serializers.ModelSerializer):
    """Output serializer for a manufacturing work order."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    bom_version = serializers.IntegerField(source="bom.version", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    quantity_remaining = serializers.DecimalField(max_digits=14, decimal_places=4, read_only=True)
    components = WorkOrderComponentSerializer(many=True, read_only=True)

    class Meta:
        model = WorkOrder
        fields = [
            "id",
            "company_code",
            "work_order_number",
            "product",
            "product_sku",
            "product_name",
            "bom",
            "bom_version",
            "warehouse",
            "warehouse_code",
            "sales_order",
            "status",
            "quantity_planned",
            "quantity_produced",
            "quantity_remaining",
            "currency",
            "estimated_unit_cost",
            "actual_unit_cost",
            "total_consumed_cost",
            "notes",
            "created_by",
            "released_at",
            "started_at",
            "completed_at",
            "cancelled_at",
            "created_at",
            "updated_at",
            "components",
        ]
        read_only_fields = fields


class WorkOrderCreateSerializer(serializers.Serializer):
    """Input validation for creating a work order."""

    product_id = serializers.UUIDField()
    warehouse_id = serializers.UUIDField()
    bom_id = serializers.UUIDField(required=False)
    sales_order_id = serializers.UUIDField(required=False)
    quantity_planned = serializers.DecimalField(
        max_digits=14, decimal_places=4, min_value=Decimal("0.0001")
    )
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class WorkOrderReleaseSerializer(serializers.Serializer):
    """Optional flag to auto-create a draft purchase requisition when stock is short."""

    create_shortage_requisition = serializers.BooleanField(required=False, default=False)


class WorkOrderCancelSerializer(serializers.Serializer):
    """Optional cancellation reason."""

    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class ProductionRecordSerializer(serializers.ModelSerializer):
    """Output serializer for a production run."""

    work_order_number = serializers.CharField(source="work_order.work_order_number", read_only=True)
    recorded_by_username = serializers.CharField(source="recorded_by.username", read_only=True)

    class Meta:
        model = ProductionRecord
        fields = [
            "id",
            "company_code",
            "work_order",
            "work_order_number",
            "quantity_produced",
            "consumed_cost",
            "unit_cost_computed",
            "recorded_by",
            "recorded_by_username",
            "notes",
            "created_at",
        ]
        read_only_fields = fields


class RecordProductionSerializer(serializers.Serializer):
    """Input validation for recording partial or full production."""

    quantity_produced = serializers.DecimalField(
        max_digits=14, decimal_places=4, min_value=Decimal("0.0001")
    )
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
