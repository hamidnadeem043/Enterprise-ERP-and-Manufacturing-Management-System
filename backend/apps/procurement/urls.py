"""URL routing for procurement under /api/v1/procurement/."""
from django.urls import path

from apps.procurement.views import (
    GoodsReceiptListView,
    PurchaseOrderCancelView,
    PurchaseOrderDetailView,
    PurchaseOrderIssueView,
    PurchaseOrderListCreateView,
    PurchaseOrderReceiveView,
    RequisitionApproveView,
    RequisitionConvertView,
    RequisitionDetailView,
    RequisitionListCreateView,
    RequisitionRejectView,
    RequisitionShortageProposalView,
    RequisitionSubmitView,
    SupplierDetailView,
    SupplierListCreateView,
)

app_name = "procurement"

urlpatterns = [
    path("suppliers/", SupplierListCreateView.as_view(), name="supplier-list-create"),
    path("suppliers/<uuid:pk>/", SupplierDetailView.as_view(), name="supplier-detail"),
    path("requisitions/", RequisitionListCreateView.as_view(), name="requisition-list-create"),
    path(
        "requisitions/propose-shortage/",
        RequisitionShortageProposalView.as_view(),
        name="requisition-propose-shortage",
    ),
    path(
        "requisitions/<uuid:pk>/",
        RequisitionDetailView.as_view(),
        name="requisition-detail",
    ),
    path(
        "requisitions/<uuid:pk>/submit/",
        RequisitionSubmitView.as_view(),
        name="requisition-submit",
    ),
    path(
        "requisitions/<uuid:pk>/approve/",
        RequisitionApproveView.as_view(),
        name="requisition-approve",
    ),
    path(
        "requisitions/<uuid:pk>/reject/",
        RequisitionRejectView.as_view(),
        name="requisition-reject",
    ),
    path(
        "requisitions/<uuid:pk>/convert/",
        RequisitionConvertView.as_view(),
        name="requisition-convert",
    ),
    path("purchase-orders/", PurchaseOrderListCreateView.as_view(), name="po-list-create"),
    path("purchase-orders/<uuid:pk>/", PurchaseOrderDetailView.as_view(), name="po-detail"),
    path("purchase-orders/<uuid:pk>/issue/", PurchaseOrderIssueView.as_view(), name="po-issue"),
    path("purchase-orders/<uuid:pk>/cancel/", PurchaseOrderCancelView.as_view(), name="po-cancel"),
    path(
        "purchase-orders/<uuid:pk>/receive/",
        PurchaseOrderReceiveView.as_view(),
        name="po-receive",
    ),
    path("receipts/", GoodsReceiptListView.as_view(), name="receipt-list"),
]
