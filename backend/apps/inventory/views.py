"""Thin DRF API views for inventory catalog, balances, ledger, receipts, and adjustments."""
from django.db import IntegrityError
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import RolePermission
from apps.accounts.roles import UserRole
from apps.inventory.selectors import (
    list_inventory_transactions,
    list_products,
    list_stock_balances,
    list_warehouses,
)
from apps.inventory.serializers import (
    InventoryTransactionSerializer,
    ProductCreateSerializer,
    ProductSerializer,
    ProductUpdateSerializer,
    StockAdjustmentSerializer,
    StockBalanceSerializer,
    StockMovementResponseSerializer,
    StockReceiptSerializer,
    WarehouseCreateSerializer,
    WarehouseSerializer,
)
from apps.inventory.services import (
    adjust_stock,
    create_product,
    create_warehouse,
    record_stock_receipt,
    update_product,
)

INVENTORY_WRITE_ROLES = (UserRole.WAREHOUSE, UserRole.MANAGER, UserRole.ADMIN)
INVENTORY_READ_ROLES = tuple(UserRole.values)


class WarehouseListCreateView(generics.ListCreateAPIView):
    """List warehouses (all operational roles) or create one (warehouse/manager/admin)."""

    permission_classes = [RolePermission]
    allowed_roles_by_method = {
        "GET": INVENTORY_READ_ROLES,
        "HEAD": INVENTORY_READ_ROLES,
        "OPTIONS": INVENTORY_READ_ROLES,
        "POST": INVENTORY_WRITE_ROLES,
    }

    def get_serializer_class(self):
        if self.request.method == "POST":
            return WarehouseCreateSerializer
        return WarehouseSerializer

    def get_queryset(self):
        return list_warehouses(company_code=self.request.user.company_code)

    @extend_schema(request=WarehouseCreateSerializer, responses={201: WarehouseSerializer})
    def post(self, request, *args, **kwargs):
        serializer = WarehouseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            warehouse = create_warehouse(
                actor=request.user,
                code=serializer.validated_data["code"],
                name=serializer.validated_data["name"],
                location=serializer.validated_data["location"],
                request=request,
            )
        except IntegrityError:
            raise ValidationError({"code": "Warehouse code already exists for this company."})
        return Response(WarehouseSerializer(warehouse).data, status=status.HTTP_201_CREATED)


class WarehouseDetailView(generics.RetrieveAPIView):
    """Retrieve a warehouse scoped to the caller's company."""

    serializer_class = WarehouseSerializer
    permission_classes = [RolePermission]
    allowed_roles = INVENTORY_READ_ROLES

    def get_queryset(self):
        return list_warehouses(company_code=self.request.user.company_code)


class ProductListCreateView(generics.ListCreateAPIView):
    """List products or create a new SKU (warehouse/manager/admin)."""

    permission_classes = [RolePermission]
    allowed_roles_by_method = {
        "GET": INVENTORY_READ_ROLES,
        "HEAD": INVENTORY_READ_ROLES,
        "OPTIONS": INVENTORY_READ_ROLES,
        "POST": INVENTORY_WRITE_ROLES,
    }

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ProductCreateSerializer
        return ProductSerializer

    def get_queryset(self):
        product_type = self.request.query_params.get("product_type")
        return list_products(
            company_code=self.request.user.company_code,
            product_type=product_type,
            search=self.request.query_params.get("search"),
        )

    @extend_schema(request=ProductCreateSerializer, responses={201: ProductSerializer})
    def post(self, request, *args, **kwargs):
        serializer = ProductCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            product = create_product(
                actor=request.user,
                sku=serializer.validated_data["sku"],
                name=serializer.validated_data["name"],
                product_type=serializer.validated_data["product_type"],
                unit_of_measure=serializer.validated_data["unit_of_measure"],
                unit_cost=serializer.validated_data["unit_cost"],
                unit_price=serializer.validated_data["unit_price"],
                reorder_level=serializer.validated_data["reorder_level"],
                request=request,
            )
        except IntegrityError:
            raise ValidationError({"sku": "SKU already exists for this company."})
        return Response(ProductSerializer(product).data, status=status.HTTP_201_CREATED)


class ProductDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a product scoped to the caller's company."""

    permission_classes = [RolePermission]
    allowed_roles_by_method = {
        "GET": INVENTORY_READ_ROLES,
        "HEAD": INVENTORY_READ_ROLES,
        "OPTIONS": INVENTORY_READ_ROLES,
        "PATCH": INVENTORY_WRITE_ROLES,
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return ProductUpdateSerializer
        return ProductSerializer

    def get_queryset(self):
        return list_products(company_code=self.request.user.company_code)

    @extend_schema(request=ProductUpdateSerializer, responses=ProductSerializer)
    def patch(self, request, *args, **kwargs):
        product = self.get_object()
        serializer = ProductUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = update_product(
            actor=request.user,
            product=product,
            name=serializer.validated_data.get("name"),
            unit_cost=serializer.validated_data.get("unit_cost"),
            unit_price=serializer.validated_data.get("unit_price"),
            reorder_level=serializer.validated_data.get("reorder_level"),
            is_active=serializer.validated_data.get("is_active"),
            request=request,
        )
        return Response(ProductSerializer(updated).data, status=status.HTTP_200_OK)


class StockBalanceListView(generics.ListAPIView):
    """Query current stock balances per product and warehouse."""

    serializer_class = StockBalanceSerializer
    permission_classes = [RolePermission]
    allowed_roles = INVENTORY_READ_ROLES

    def get_queryset(self):
        return list_stock_balances(
            company_code=self.request.user.company_code,
            product_id=self.request.query_params.get("product_id"),
            warehouse_id=self.request.query_params.get("warehouse_id"),
            search=self.request.query_params.get("search"),
        )


class InventoryTransactionListView(generics.ListAPIView):
    """Read-only view of the append-only inventory ledger."""

    serializer_class = InventoryTransactionSerializer
    permission_classes = [RolePermission]
    allowed_roles = INVENTORY_READ_ROLES

    def get_queryset(self):
        return list_inventory_transactions(
            company_code=self.request.user.company_code,
            product_id=self.request.query_params.get("product_id"),
            warehouse_id=self.request.query_params.get("warehouse_id"),
            transaction_type=self.request.query_params.get("transaction_type"),
        )


class StockReceiptView(APIView):
    """Record a direct stock receipt into a warehouse."""

    permission_classes = [RolePermission]
    allowed_roles = INVENTORY_WRITE_ROLES

    @extend_schema(
        request=StockReceiptSerializer,
        responses={201: StockMovementResponseSerializer},
    )
    def post(self, request):
        serializer = StockReceiptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = generics.get_object_or_404(
            list_products(company_code=request.user.company_code),
            pk=serializer.validated_data["product_id"],
        )
        warehouse = generics.get_object_or_404(
            list_warehouses(company_code=request.user.company_code),
            pk=serializer.validated_data["warehouse_id"],
        )
        tx, balance = record_stock_receipt(
            actor=request.user,
            product=product,
            warehouse=warehouse,
            quantity=serializer.validated_data["quantity"],
            unit_cost=serializer.validated_data.get("unit_cost"),
            reference_type="inventory.DirectReceipt",
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(
            {
                "transaction": InventoryTransactionSerializer(tx).data,
                "balance": StockBalanceSerializer(balance).data,
            },
            status=status.HTTP_201_CREATED,
        )


class StockAdjustmentView(APIView):
    """Record an audited stock adjustment."""

    permission_classes = [RolePermission]
    allowed_roles = INVENTORY_WRITE_ROLES

    @extend_schema(
        request=StockAdjustmentSerializer,
        responses={201: StockMovementResponseSerializer},
    )
    def post(self, request):
        serializer = StockAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = generics.get_object_or_404(
            list_products(company_code=request.user.company_code),
            pk=serializer.validated_data["product_id"],
        )
        warehouse = generics.get_object_or_404(
            list_warehouses(company_code=request.user.company_code),
            pk=serializer.validated_data["warehouse_id"],
        )
        tx, balance = adjust_stock(
            actor=request.user,
            product=product,
            warehouse=warehouse,
            quantity_delta=serializer.validated_data["quantity_delta"],
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(
            {
                "transaction": InventoryTransactionSerializer(tx).data,
                "balance": StockBalanceSerializer(balance).data,
            },
            status=status.HTTP_201_CREATED,
        )
