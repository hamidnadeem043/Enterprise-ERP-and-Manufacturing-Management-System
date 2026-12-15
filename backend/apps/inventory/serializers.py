"""DRF serializers for inventory models and stock operations."""
from decimal import Decimal

from rest_framework import serializers

from apps.inventory.models import (
    InventoryTransaction,
    Product,
    ProductType,
    StockBalance,
    Warehouse,
)


class WarehouseSerializer(serializers.ModelSerializer):
    """Warehouse output representation."""

    class Meta:
        model = Warehouse
        fields = [
            "id",
            "company_code",
            "code",
            "name",
            "location",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class WarehouseCreateSerializer(serializers.Serializer):
    """Input validation for warehouse creation."""

    code = serializers.CharField(max_length=32, min_length=2, trim_whitespace=True)
    name = serializers.CharField(max_length=150, min_length=2, trim_whitespace=True)
    location = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class ProductSerializer(serializers.ModelSerializer):
    """Product output representation."""

    class Meta:
        model = Product
        fields = [
            "id",
            "company_code",
            "sku",
            "name",
            "product_type",
            "unit_of_measure",
            "unit_cost",
            "unit_price",
            "currency",
            "reorder_level",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ProductCreateSerializer(serializers.Serializer):
    """Input validation for product creation."""

    sku = serializers.CharField(max_length=64, min_length=2, trim_whitespace=True)
    name = serializers.CharField(max_length=200, min_length=2, trim_whitespace=True)
    product_type = serializers.ChoiceField(choices=ProductType.choices)
    unit_of_measure = serializers.CharField(
        max_length=16, min_length=1, default="EA", trim_whitespace=True
    )
    unit_cost = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0000"),
        default=Decimal("0.0000"),
    )
    unit_price = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        default=Decimal("0.00"),
    )
    reorder_level = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0000"),
        default=Decimal("0.0000"),
    )


class ProductUpdateSerializer(serializers.Serializer):
    """Input validation for product updates."""

    name = serializers.CharField(max_length=200, min_length=2, required=False, trim_whitespace=True)
    unit_cost = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0000"),
        required=False,
    )
    unit_price = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
    )
    reorder_level = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0000"),
        required=False,
    )
    is_active = serializers.BooleanField(required=False)


class StockBalanceSerializer(serializers.ModelSerializer):
    """Materialized stock balance per product and warehouse."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    quantity_available = serializers.DecimalField(
        max_digits=14, decimal_places=4, read_only=True
    )

    class Meta:
        model = StockBalance
        fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "warehouse",
            "warehouse_code",
            "warehouse_name",
            "quantity_on_hand",
            "quantity_reserved",
            "quantity_available",
            "average_unit_cost",
            "inventory_value",
            "updated_at",
        ]
        read_only_fields = fields


class InventoryTransactionSerializer(serializers.ModelSerializer):
    """Immutable inventory ledger entry representation."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = InventoryTransaction
        fields = [
            "id",
            "product",
            "product_sku",
            "warehouse",
            "warehouse_code",
            "transaction_type",
            "quantity_delta",
            "reserved_delta",
            "unit_cost",
            "total_cost",
            "currency",
            "reference_type",
            "reference_id",
            "notes",
            "created_by",
            "created_by_username",
            "created_at",
        ]
        read_only_fields = fields


class StockReceiptSerializer(serializers.Serializer):
    """Input validation for direct warehouse stock receipt."""

    product_id = serializers.UUIDField()
    warehouse_id = serializers.UUIDField()
    quantity = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0001"),
    )
    unit_cost = serializers.DecimalField(
        max_digits=14,
        decimal_places=4,
        min_value=Decimal("0.0000"),
        required=False,
    )
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class StockAdjustmentSerializer(serializers.Serializer):
    """Input validation for cycle-count / shrinkage adjustment."""

    product_id = serializers.UUIDField()
    warehouse_id = serializers.UUIDField()
    quantity_delta = serializers.DecimalField(max_digits=14, decimal_places=4)
    notes = serializers.CharField(max_length=255, min_length=3, trim_whitespace=True)

    def validate_quantity_delta(self, value: Decimal) -> Decimal:
        if value == Decimal("0"):
            raise serializers.ValidationError("quantity_delta must be non-zero.")
        return value


class StockMovementResponseSerializer(serializers.Serializer):
    """Combined ledger entry + updated balance response."""

    transaction = InventoryTransactionSerializer()
    balance = StockBalanceSerializer()
