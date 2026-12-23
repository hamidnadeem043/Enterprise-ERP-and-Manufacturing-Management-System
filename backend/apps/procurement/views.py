"""Thin DRF API views for suppliers, requisitions, purchase orders, and goods receipts."""
from django.db import IntegrityError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.procurement.permissions import ProcurementPermission
from apps.procurement.selectors import (
    list_goods_receipts,
    list_purchase_orders,
    list_requisitions,
    list_suppliers,
)
from apps.procurement.serializers import (
    GoodsReceiptCreateSerializer,
    GoodsReceiptSerializer,
    PurchaseOrderCancelSerializer,
    PurchaseOrderCreateSerializer,
    PurchaseOrderSerializer,
    PurchaseRequisitionCreateSerializer,
    PurchaseRequisitionSerializer,
    RequisitionConvertSerializer,
    RequisitionRejectSerializer,
    ShortageProposalRequestSerializer,
    ShortageProposalResponseSerializer,
    SupplierCreateSerializer,
    SupplierSerializer,
    SupplierUpdateSerializer,
)
from apps.procurement.services import (
    approve_requisition,
    cancel_purchase_order,
    convert_requisition_to_po,
    create_purchase_order,
    create_purchase_requisition,
    create_supplier,
    issue_purchase_order,
    propose_requisition_for_shortage,
    receive_purchase_order,
    reject_requisition,
    submit_requisition,
    update_supplier,
)


class SupplierListCreateView(generics.ListCreateAPIView):
    """List or create suppliers within the caller's company."""

    permission_classes = [ProcurementPermission]
    procurement_resource = "supplier"

    @property
    def procurement_action(self):
        return "supplier_write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return SupplierCreateSerializer
        return SupplierSerializer

    def get_queryset(self):
        return list_suppliers(company_code=self.request.user.company_code)

    @extend_schema(request=SupplierCreateSerializer, responses={201: SupplierSerializer})
    def post(self, request, *args, **kwargs):
        serializer = SupplierCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            supplier = create_supplier(
                actor=request.user,
                code=serializer.validated_data["code"],
                name=serializer.validated_data["name"],
                email=serializer.validated_data["email"],
                phone=serializer.validated_data["phone"],
                payment_terms_days=serializer.validated_data["payment_terms_days"],
                request=request,
            )
        except IntegrityError:
            raise ValidationError({"code": "Supplier code already exists for this company."})
        return Response(SupplierSerializer(supplier).data, status=status.HTTP_201_CREATED)


class SupplierDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a supplier within the caller's company."""

    permission_classes = [ProcurementPermission]
    procurement_resource = "supplier"
    http_method_names = ["get", "patch", "head", "options"]

    @property
    def procurement_action(self):
        return "supplier_write" if self.request.method == "PATCH" else None

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return SupplierUpdateSerializer
        return SupplierSerializer

    def get_queryset(self):
        return list_suppliers(company_code=self.request.user.company_code)

    @extend_schema(request=SupplierUpdateSerializer, responses=SupplierSerializer)
    def patch(self, request, *args, **kwargs):
        supplier = self.get_object()
        serializer = SupplierUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = update_supplier(
            actor=request.user,
            supplier=supplier,
            name=serializer.validated_data.get("name"),
            email=serializer.validated_data.get("email"),
            phone=serializer.validated_data.get("phone"),
            payment_terms_days=serializer.validated_data.get("payment_terms_days"),
            is_active=serializer.validated_data.get("is_active"),
            request=request,
        )
        return Response(SupplierSerializer(updated).data, status=status.HTTP_200_OK)


class RequisitionListCreateView(generics.ListCreateAPIView):
    """List or create purchase requisitions."""

    permission_classes = [ProcurementPermission]
    procurement_resource = "requisition"

    @property
    def procurement_action(self):
        return "requisition_write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return PurchaseRequisitionCreateSerializer
        return PurchaseRequisitionSerializer

    def get_queryset(self):
        return list_requisitions(
            company_code=self.request.user.company_code,
            status=self.request.query_params.get("status"),
            search=self.request.query_params.get("search"),
        )

    @extend_schema(
        request=PurchaseRequisitionCreateSerializer,
        responses={201: PurchaseRequisitionSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = PurchaseRequisitionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        req = create_purchase_requisition(
            actor=request.user,
            warehouse_id=serializer.validated_data["warehouse_id"],
            reason=serializer.validated_data["reason"],
            lines=serializer.validated_data["lines"],
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(PurchaseRequisitionSerializer(req).data, status=status.HTTP_201_CREATED)


class RequisitionDetailView(generics.RetrieveAPIView):
    """Retrieve a single purchase requisition within company scope."""

    serializer_class = PurchaseRequisitionSerializer
    permission_classes = [ProcurementPermission]
    procurement_resource = "requisition"

    def get_queryset(self):
        return list_requisitions(company_code=self.request.user.company_code)


class RequisitionShortageProposalView(APIView):
    """Compute material shortages (needed minus available) and optionally create a draft PR."""

    permission_classes = [ProcurementPermission]
    procurement_action = "requisition_write"

    @extend_schema(
        request=ShortageProposalRequestSerializer,
        responses={200: ShortageProposalResponseSerializer},
    )
    def post(self, request):
        serializer = ShortageProposalRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        shortages, req = propose_requisition_for_shortage(
            actor=request.user,
            warehouse_id=serializer.validated_data["warehouse_id"],
            requirements=serializer.validated_data["requirements"],
            reason=serializer.validated_data["reason"],
            auto_create_draft=serializer.validated_data["auto_create_draft"],
            request=request,
        )
        return Response(
            {
                "shortages": shortages,
                "requisition": PurchaseRequisitionSerializer(req).data if req else None,
            },
            status=status.HTTP_200_OK,
        )


class RequisitionSubmitView(APIView):
    """Submit a draft requisition for approval."""

    permission_classes = [ProcurementPermission]
    procurement_action = "requisition_write"

    @extend_schema(request=None, responses=PurchaseRequisitionSerializer)
    def post(self, request, pk):
        req = generics.get_object_or_404(
            list_requisitions(company_code=request.user.company_code),
            pk=pk,
        )
        updated = submit_requisition(actor=request.user, requisition=req, request=request)
        return Response(PurchaseRequisitionSerializer(updated).data, status=status.HTTP_200_OK)


class RequisitionApproveView(APIView):
    """Approve a submitted requisition (enforces separation of duties)."""

    permission_classes = [ProcurementPermission]
    procurement_action = "requisition_review"

    @extend_schema(request=None, responses=PurchaseRequisitionSerializer)
    def post(self, request, pk):
        req = generics.get_object_or_404(
            list_requisitions(company_code=request.user.company_code),
            pk=pk,
        )
        updated = approve_requisition(actor=request.user, requisition=req, request=request)
        return Response(PurchaseRequisitionSerializer(updated).data, status=status.HTTP_200_OK)


class RequisitionRejectView(APIView):
    """Reject a submitted requisition (enforces separation of duties)."""

    permission_classes = [ProcurementPermission]
    procurement_action = "requisition_review"

    @extend_schema(request=RequisitionRejectSerializer, responses=PurchaseRequisitionSerializer)
    def post(self, request, pk):
        req = generics.get_object_or_404(
            list_requisitions(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = RequisitionRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = reject_requisition(
            actor=request.user,
            requisition=req,
            reason=serializer.validated_data["reason"],
            request=request,
        )
        return Response(PurchaseRequisitionSerializer(updated).data, status=status.HTTP_200_OK)


class RequisitionConvertView(APIView):
    """Convert an approved requisition into a draft purchase order."""

    permission_classes = [ProcurementPermission]
    procurement_action = "po_write"

    @extend_schema(
        request=RequisitionConvertSerializer,
        responses={201: PurchaseOrderSerializer},
    )
    def post(self, request, pk):
        req = generics.get_object_or_404(
            list_requisitions(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = RequisitionConvertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        po = convert_requisition_to_po(
            actor=request.user,
            requisition=req,
            supplier_id=serializer.validated_data["supplier_id"],
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(PurchaseOrderSerializer(po).data, status=status.HTTP_201_CREATED)


class PurchaseOrderListCreateView(generics.ListCreateAPIView):
    """List or create purchase orders."""

    permission_classes = [ProcurementPermission]
    procurement_resource = "po"

    @property
    def procurement_action(self):
        return "po_write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return PurchaseOrderCreateSerializer
        return PurchaseOrderSerializer

    def get_queryset(self):
        return list_purchase_orders(
            company_code=self.request.user.company_code,
            status=self.request.query_params.get("status"),
            search=self.request.query_params.get("search"),
        )

    @extend_schema(request=PurchaseOrderCreateSerializer, responses={201: PurchaseOrderSerializer})
    def post(self, request, *args, **kwargs):
        serializer = PurchaseOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        po = create_purchase_order(
            actor=request.user,
            supplier_id=serializer.validated_data["supplier_id"],
            warehouse_id=serializer.validated_data["warehouse_id"],
            lines=serializer.validated_data["lines"],
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(PurchaseOrderSerializer(po).data, status=status.HTTP_201_CREATED)


class PurchaseOrderDetailView(generics.RetrieveAPIView):
    """Retrieve a single purchase order within company scope."""

    serializer_class = PurchaseOrderSerializer
    permission_classes = [ProcurementPermission]
    procurement_resource = "po"

    def get_queryset(self):
        return list_purchase_orders(company_code=self.request.user.company_code)


class PurchaseOrderIssueView(APIView):
    """Issue a draft purchase order (enforces separation of duties)."""

    permission_classes = [ProcurementPermission]
    procurement_action = "po_issue"

    @extend_schema(request=None, responses=PurchaseOrderSerializer)
    def post(self, request, pk):
        po = generics.get_object_or_404(
            list_purchase_orders(company_code=request.user.company_code),
            pk=pk,
        )
        updated = issue_purchase_order(actor=request.user, purchase_order=po, request=request)
        return Response(PurchaseOrderSerializer(updated).data, status=status.HTTP_200_OK)


class PurchaseOrderCancelView(APIView):
    """Cancel a draft or unreceived issued purchase order."""

    permission_classes = [ProcurementPermission]
    procurement_action = "po_write"

    @extend_schema(request=PurchaseOrderCancelSerializer, responses=PurchaseOrderSerializer)
    def post(self, request, pk):
        po = generics.get_object_or_404(
            list_purchase_orders(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = PurchaseOrderCancelSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        updated = cancel_purchase_order(
            actor=request.user,
            purchase_order=po,
            reason=serializer.validated_data["reason"],
            request=request,
        )
        return Response(PurchaseOrderSerializer(updated).data, status=status.HTTP_200_OK)


class PurchaseOrderReceiveView(APIView):
    """Record a partial or full goods receipt (warehouse, manager, or admin)."""

    permission_classes = [ProcurementPermission]
    procurement_action = "receive"

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Unique key preventing duplicate receipt application on retries.",
            )
        ],
        request=GoodsReceiptCreateSerializer,
        responses={201: GoodsReceiptSerializer},
    )
    def post(self, request, pk):
        po = generics.get_object_or_404(
            list_purchase_orders(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = GoodsReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        http_status, payload, _ = receive_purchase_order(
            actor=request.user,
            purchase_order=po,
            lines=serializer.validated_data["lines"],
            idempotency_key=request.headers.get("Idempotency-Key", ""),
            receipt_number=serializer.validated_data.get("receipt_number"),
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(payload, status=http_status)


class GoodsReceiptListView(generics.ListAPIView):
    """List goods receipts within the caller's company scope."""

    serializer_class = GoodsReceiptSerializer
    permission_classes = [ProcurementPermission]
    procurement_resource = "receipt"

    def get_queryset(self):
        return list_goods_receipts(
            company_code=self.request.user.company_code,
            purchase_order_id=self.request.query_params.get("purchase_order_id"),
        )
