"""Thin DRF API views for customers and sales orders."""
from django.db import IntegrityError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import RolePermission
from apps.accounts.roles import UserRole
from apps.sales.permissions import SalesOrderObjectPermission
from apps.sales.selectors import (
    list_customers,
    list_sales_orders_for_company,
    list_sales_orders_for_user,
)
from apps.sales.serializers import (
    CustomerCreateSerializer,
    CustomerSerializer,
    CustomerUpdateSerializer,
    SalesOrderCancelSerializer,
    SalesOrderCreateSerializer,
    SalesOrderLifecycleSerializer,
    SalesOrderSerializer,
)
from apps.sales.services import (
    cancel_sales_order,
    create_customer,
    create_sales_order,
    dispatch_sales_order,
    get_sales_order_lifecycle,
    reserve_sales_order,
    update_customer,
)

CUSTOMER_READ_ROLES = (UserRole.SALES, UserRole.FINANCE, UserRole.MANAGER, UserRole.ADMIN)
CUSTOMER_WRITE_ROLES = (UserRole.SALES, UserRole.MANAGER, UserRole.ADMIN)


class CustomerListCreateView(generics.ListCreateAPIView):
    """List or create customers within the caller's company scope."""

    permission_classes = [RolePermission]
    allowed_roles_by_method = {
        "GET": CUSTOMER_READ_ROLES,
        "HEAD": CUSTOMER_READ_ROLES,
        "OPTIONS": CUSTOMER_READ_ROLES,
        "POST": CUSTOMER_WRITE_ROLES,
    }

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CustomerCreateSerializer
        return CustomerSerializer

    def get_queryset(self):
        return list_customers(company_code=self.request.user.company_code)

    @extend_schema(request=CustomerCreateSerializer, responses={201: CustomerSerializer})
    def post(self, request, *args, **kwargs):
        serializer = CustomerCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            customer = create_customer(
                actor=request.user,
                code=serializer.validated_data["code"],
                name=serializer.validated_data["name"],
                email=serializer.validated_data["email"],
                phone=serializer.validated_data["phone"],
                billing_address=serializer.validated_data["billing_address"],
                request=request,
            )
        except IntegrityError:
            raise ValidationError({"code": "Customer code already exists for this company."})
        return Response(CustomerSerializer(customer).data, status=status.HTTP_201_CREATED)


class CustomerDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a customer scoped to the caller's company."""

    permission_classes = [RolePermission]
    allowed_roles_by_method = {
        "GET": CUSTOMER_READ_ROLES,
        "HEAD": CUSTOMER_READ_ROLES,
        "OPTIONS": CUSTOMER_READ_ROLES,
        "PATCH": CUSTOMER_WRITE_ROLES,
    }
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return CustomerUpdateSerializer
        return CustomerSerializer

    def get_queryset(self):
        return list_customers(company_code=self.request.user.company_code)

    @extend_schema(request=CustomerUpdateSerializer, responses=CustomerSerializer)
    def patch(self, request, *args, **kwargs):
        customer = self.get_object()
        serializer = CustomerUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = update_customer(
            actor=request.user,
            customer=customer,
            name=serializer.validated_data.get("name"),
            email=serializer.validated_data.get("email"),
            phone=serializer.validated_data.get("phone"),
            billing_address=serializer.validated_data.get("billing_address"),
            is_active=serializer.validated_data.get("is_active"),
            request=request,
        )
        return Response(CustomerSerializer(updated).data, status=status.HTTP_200_OK)


class SalesOrderListCreateView(generics.ListCreateAPIView):
    """List visible sales orders or idempotently create a new sales order."""

    permission_classes = [SalesOrderObjectPermission]

    @property
    def sales_action(self) -> str | None:
        return "create" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return SalesOrderCreateSerializer
        return SalesOrderSerializer

    def get_queryset(self):
        return list_sales_orders_for_user(
            user=self.request.user,
            status=self.request.query_params.get("status"),
            search=self.request.query_params.get("search"),
        )

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Unique per-user key to make order creation idempotent across retries.",
            )
        ],
        request=SalesOrderCreateSerializer,
        responses={201: SalesOrderSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = SalesOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        idempotency_key = request.headers.get("Idempotency-Key", "")
        http_status, payload, _ = create_sales_order(
            actor=request.user,
            customer_id=serializer.validated_data["customer_id"],
            warehouse_id=serializer.validated_data["warehouse_id"],
            lines=serializer.validated_data["lines"],
            idempotency_key=idempotency_key,
            auto_reserve=serializer.validated_data["auto_reserve"],
            priority=serializer.validated_data["priority"],
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(payload, status=http_status)


class SalesOrderDetailView(generics.RetrieveAPIView):
    """Retrieve a sales order with object-level IDOR checks."""

    serializer_class = SalesOrderSerializer
    permission_classes = [SalesOrderObjectPermission]

    def get_queryset(self):
        return list_sales_orders_for_company(company_code=self.request.user.company_code)


class SalesOrderReserveView(APIView):
    """Reserve stock for a DRAFT sales order."""

    permission_classes = [SalesOrderObjectPermission]
    sales_action = "reserve"

    @extend_schema(request=None, responses=SalesOrderSerializer)
    def post(self, request, pk):
        order = generics.get_object_or_404(
            list_sales_orders_for_company(company_code=request.user.company_code),
            pk=pk,
        )
        self.check_object_permissions(request, order)
        updated = reserve_sales_order(actor=request.user, order=order, request=request)
        return Response(SalesOrderSerializer(updated).data, status=status.HTTP_200_OK)


class SalesOrderCancelView(APIView):
    """Cancel a DRAFT or RESERVED sales order and release reservations."""

    permission_classes = [SalesOrderObjectPermission]
    sales_action = "cancel"

    @extend_schema(request=SalesOrderCancelSerializer, responses=SalesOrderSerializer)
    def post(self, request, pk):
        order = generics.get_object_or_404(
            list_sales_orders_for_company(company_code=request.user.company_code),
            pk=pk,
        )
        self.check_object_permissions(request, order)
        serializer = SalesOrderCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        updated = cancel_sales_order(
            actor=request.user,
            order=order,
            reason=serializer.validated_data["reason"],
            request=request,
        )
        return Response(SalesOrderSerializer(updated).data, status=status.HTTP_200_OK)


class SalesOrderDispatchView(APIView):
    """Dispatch a RESERVED sales order (warehouse, manager, or admin)."""

    permission_classes = [SalesOrderObjectPermission]
    sales_action = "dispatch"

    @extend_schema(request=None, responses=SalesOrderSerializer)
    def post(self, request, pk):
        order = generics.get_object_or_404(
            list_sales_orders_for_company(company_code=request.user.company_code),
            pk=pk,
        )
        self.check_object_permissions(request, order)
        updated = dispatch_sales_order(actor=request.user, order=order, request=request)
        return Response(SalesOrderSerializer(updated).data, status=status.HTTP_200_OK)


class SalesOrderLifecycleView(APIView):
    """Return RBAC-safe Order-to-Cash 5-stage progress for a sales order."""

    permission_classes = [SalesOrderObjectPermission]

    @extend_schema(responses=SalesOrderLifecycleSerializer)
    def get(self, request, pk):
        order = generics.get_object_or_404(
            list_sales_orders_for_company(company_code=request.user.company_code),
            pk=pk,
        )
        self.check_object_permissions(request, order)
        data = get_sales_order_lifecycle(actor=request.user, order=order)
        return Response(SalesOrderLifecycleSerializer(data).data, status=status.HTTP_200_OK)
