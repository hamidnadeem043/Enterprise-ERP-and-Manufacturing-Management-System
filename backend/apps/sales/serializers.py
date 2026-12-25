"""DRF serializers for customers and sales orders."""
from decimal import Decimal

from rest_framework import serializers

from apps.sales.models import (
    Customer,
    SalesOrder,
    SalesOrderLine,
    SalesOrderPriority,
)


class CustomerSerializer(serializers.ModelSerializer):
    """Customer output representation."""

    class Meta:
        model = Customer
        fields = [
            "id",
            "company_code",
            "code",
            "name",
            "email",
            "phone",
            "billing_address",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CustomerCreateSerializer(serializers.Serializer):
    """Input validation for creating a customer."""

    code = serializers.CharField(max_length=32, min_length=2, trim_whitespace=True)
    name = serializers.CharField(max_length=200, min_length=2, trim_whitespace=True)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    billing_address = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )


class CustomerUpdateSerializer(serializers.Serializer):
    """Input validation for updating a customer."""

    name = serializers.CharField(max_length=200, min_length=2, required=False, trim_whitespace=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    billing_address = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class SalesOrderLineSerializer(serializers.ModelSerializer):
    """Serialized order line with snapshotted price and currency."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = SalesOrderLine
        fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "quantity",
            "unit_price_snapshot",
            "currency",
            "line_total",
        ]
        read_only_fields = fields


class SalesOrderSerializer(serializers.ModelSerializer):
    """Serialized sales order with nested lines."""

    customer_code = serializers.CharField(source="customer.code", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    lines = SalesOrderLineSerializer(many=True, read_only=True)

    class Meta:
        model = SalesOrder
        fields = [
            "id",
            "company_code",
            "order_number",
            "customer",
            "customer_code",
            "customer_name",
            "warehouse",
            "warehouse_code",
            "status",
            "priority",
            "currency",
            "subtotal_amount",
            "tax_amount",
            "total_amount",
            "notes",
            "created_by",
            "created_by_username",
            "reserved_at",
            "dispatched_at",
            "cancelled_at",
            "created_at",
            "updated_at",
            "lines",
        ]
        read_only_fields = fields


class SalesOrderLineInputSerializer(serializers.Serializer):
    """Input line item for order creation."""

    product_id = serializers.UUIDField()
    quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0001"),
    )


class SalesOrderCreateSerializer(serializers.Serializer):
    """Input validation for creating a sales order."""

    customer_id = serializers.UUIDField()
    warehouse_id = serializers.UUIDField()
    auto_reserve = serializers.BooleanField(required=False, default=True)
    priority = serializers.ChoiceField(
        choices=SalesOrderPriority.choices,
        required=False,
        default=SalesOrderPriority.STANDARD,
    )
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    lines = SalesOrderLineInputSerializer(many=True, min_length=1, max_length=100)

    def validate_lines(self, lines):
        seen_products = set()
        for line in lines:
            pid = line["product_id"]
            if pid in seen_products:
                raise serializers.ValidationError(
                    "Duplicate product_id in order lines is not allowed; combine quantities."
                )
            seen_products.add(pid)
        return lines


class SalesOrderCancelSerializer(serializers.Serializer):
    """Optional cancellation reason."""

    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class LifecycleStageSerializer(serializers.Serializer):
    """One step in the Order-to-Cash lifecycle progression."""

    key = serializers.CharField()
    label = serializers.CharField()
    state = serializers.ChoiceField(choices=("completed", "current", "pending", "cancelled"))
    reference = serializers.CharField(allow_null=True)
    detail_id = serializers.UUIDField(allow_null=True)
    timestamp = serializers.DateTimeField(allow_null=True)


class SalesOrderLifecycleSerializer(serializers.Serializer):
    """Order-to-Cash progress payload for Sales Order detail stepper."""

    order_id = serializers.UUIDField()
    order_number = serializers.CharField()
    status = serializers.CharField()
    stages = LifecycleStageSerializer(many=True)
