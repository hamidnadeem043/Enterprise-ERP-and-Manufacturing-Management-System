"""Thin DRF API views for BOMs, multi-level explosion, work orders, and production."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.manufacturing.permissions import ManufacturingPermission
from apps.manufacturing.selectors import list_boms, list_production_records, list_work_orders
from apps.manufacturing.serializers import (
    BOMExplodeQuerySerializer,
    BOMExplodeResponseSerializer,
    BillOfMaterialsCreateSerializer,
    BillOfMaterialsSerializer,
    ProductionRecordSerializer,
    RecordProductionSerializer,
    WorkOrderCancelSerializer,
    WorkOrderCreateSerializer,
    WorkOrderReleaseSerializer,
    WorkOrderSerializer,
)
from apps.manufacturing.services import (
    activate_bom,
    cancel_work_order,
    complete_work_order,
    create_bom,
    create_work_order,
    explode_bom_requirements,
    record_production,
    release_work_order,
)


class BOMListCreateView(generics.ListCreateAPIView):
    """List BOMs or create a new versioned BOM (cycle-checked)."""

    permission_classes = [ManufacturingPermission]

    @property
    def mfg_action(self):
        return "write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return BillOfMaterialsCreateSerializer
        return BillOfMaterialsSerializer

    def get_queryset(self):
        active_param = self.request.query_params.get("active_only")
        return list_boms(
            company_code=self.request.user.company_code,
            product_id=self.request.query_params.get("product_id"),
            active_only=(active_param == "true"),
        )

    @extend_schema(
        request=BillOfMaterialsCreateSerializer,
        responses={201: BillOfMaterialsSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = BillOfMaterialsCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        bom = create_bom(
            actor=request.user,
            product_id=serializer.validated_data["product_id"],
            lines=serializer.validated_data["lines"],
            activate=serializer.validated_data["activate"],
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(BillOfMaterialsSerializer(bom).data, status=status.HTTP_201_CREATED)


class BOMDetailView(generics.RetrieveAPIView):
    """Retrieve a BOM version within company scope."""

    serializer_class = BillOfMaterialsSerializer
    permission_classes = [ManufacturingPermission]

    def get_queryset(self):
        return list_boms(company_code=self.request.user.company_code)


class BOMActivateView(APIView):
    """Activate a specific BOM version for its target product."""

    permission_classes = [ManufacturingPermission]
    mfg_action = "write"

    @extend_schema(request=None, responses=BillOfMaterialsSerializer)
    def post(self, request, pk):
        bom = generics.get_object_or_404(
            list_boms(company_code=request.user.company_code),
            pk=pk,
        )
        activated = activate_bom(actor=request.user, bom=bom, request=request)
        return Response(BillOfMaterialsSerializer(activated).data, status=status.HTTP_200_OK)


class BOMExplodeView(APIView):
    """Explode a BOM recursively to total leaf raw-material requirements."""

    permission_classes = [ManufacturingPermission]

    @extend_schema(
        parameters=[BOMExplodeQuerySerializer],
        responses=BOMExplodeResponseSerializer,
    )
    def get(self, request, pk):
        bom = generics.get_object_or_404(
            list_boms(company_code=request.user.company_code),
            pk=pk,
        )
        query = BOMExplodeQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        result = explode_bom_requirements(
            company_code=request.user.company_code,
            product=bom.product,
            quantity=query.validated_data["quantity"],
            bom=bom,
        )
        return Response(result, status=status.HTTP_200_OK)


class WorkOrderListCreateView(generics.ListCreateAPIView):
    """List work orders or create a planned work order from a BOM."""

    permission_classes = [ManufacturingPermission]

    @property
    def mfg_action(self):
        return "write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return WorkOrderCreateSerializer
        return WorkOrderSerializer

    def get_queryset(self):
        return list_work_orders(
            company_code=self.request.user.company_code,
            status=self.request.query_params.get("status"),
            search=self.request.query_params.get("search"),
        )

    @extend_schema(request=WorkOrderCreateSerializer, responses={201: WorkOrderSerializer})
    def post(self, request, *args, **kwargs):
        serializer = WorkOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        wo = create_work_order(
            actor=request.user,
            product_id=serializer.validated_data["product_id"],
            warehouse_id=serializer.validated_data["warehouse_id"],
            quantity_planned=serializer.validated_data["quantity_planned"],
            bom_id=serializer.validated_data.get("bom_id"),
            sales_order_id=serializer.validated_data.get("sales_order_id"),
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(WorkOrderSerializer(wo).data, status=status.HTTP_201_CREATED)


class WorkOrderDetailView(generics.RetrieveAPIView):
    """Retrieve a single work order within company scope."""

    serializer_class = WorkOrderSerializer
    permission_classes = [ManufacturingPermission]

    def get_queryset(self):
        return list_work_orders(company_code=self.request.user.company_code)


class WorkOrderReleaseView(APIView):
    """Release a planned work order by reserving all required BOM components."""

    permission_classes = [ManufacturingPermission]
    mfg_action = "write"

    @extend_schema(request=WorkOrderReleaseSerializer, responses=WorkOrderSerializer)
    def post(self, request, pk):
        wo = generics.get_object_or_404(
            list_work_orders(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = WorkOrderReleaseSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        released = release_work_order(
            actor=request.user,
            work_order=wo,
            create_shortage_requisition=serializer.validated_data["create_shortage_requisition"],
            request=request,
        )
        return Response(WorkOrderSerializer(released).data, status=status.HTTP_200_OK)


class WorkOrderProduceView(APIView):
    """Idempotently record partial or full production for a released/in-progress work order."""

    permission_classes = [ManufacturingPermission]
    mfg_action = "write"

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Unique key preventing duplicate production recording on retries.",
            )
        ],
        request=RecordProductionSerializer,
        responses={201: ProductionRecordSerializer},
    )
    def post(self, request, pk):
        wo = generics.get_object_or_404(
            list_work_orders(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = RecordProductionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        http_status, payload, _ = record_production(
            actor=request.user,
            work_order=wo,
            quantity_produced=serializer.validated_data["quantity_produced"],
            idempotency_key=request.headers.get("Idempotency-Key", ""),
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(payload, status=http_status)


class WorkOrderCompleteView(APIView):
    """Complete an in-progress or released work order and release unused reservations."""

    permission_classes = [ManufacturingPermission]
    mfg_action = "write"

    @extend_schema(request=None, responses=WorkOrderSerializer)
    def post(self, request, pk):
        wo = generics.get_object_or_404(
            list_work_orders(company_code=request.user.company_code),
            pk=pk,
        )
        completed = complete_work_order(actor=request.user, work_order=wo, request=request)
        return Response(WorkOrderSerializer(completed).data, status=status.HTTP_200_OK)


class WorkOrderCancelView(APIView):
    """Cancel a planned or released work order and release component reservations."""

    permission_classes = [ManufacturingPermission]
    mfg_action = "write"

    @extend_schema(request=WorkOrderCancelSerializer, responses=WorkOrderSerializer)
    def post(self, request, pk):
        wo = generics.get_object_or_404(
            list_work_orders(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = WorkOrderCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        cancelled = cancel_work_order(
            actor=request.user,
            work_order=wo,
            reason=serializer.validated_data["reason"],
            request=request,
        )
        return Response(WorkOrderSerializer(cancelled).data, status=status.HTTP_200_OK)


class ProductionRecordListView(generics.ListAPIView):
    """List production output records within company scope."""

    serializer_class = ProductionRecordSerializer
    permission_classes = [ManufacturingPermission]

    def get_queryset(self):
        return list_production_records(
            company_code=self.request.user.company_code,
            work_order_id=self.request.query_params.get("work_order_id"),
        )
