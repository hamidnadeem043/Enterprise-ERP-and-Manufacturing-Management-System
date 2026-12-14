"""URL routing for manufacturing under /api/v1/manufacturing/."""
from django.urls import path

from apps.manufacturing.views import (
    BOMActivateView,
    BOMDetailView,
    BOMExplodeView,
    BOMListCreateView,
    ProductionRecordListView,
    WorkOrderCancelView,
    WorkOrderCompleteView,
    WorkOrderDetailView,
    WorkOrderListCreateView,
    WorkOrderProduceView,
    WorkOrderReleaseView,
)

app_name = "manufacturing"

urlpatterns = [
    path("boms/", BOMListCreateView.as_view(), name="bom-list-create"),
    path("boms/<uuid:pk>/", BOMDetailView.as_view(), name="bom-detail"),
    path("boms/<uuid:pk>/activate/", BOMActivateView.as_view(), name="bom-activate"),
    path("boms/<uuid:pk>/explode/", BOMExplodeView.as_view(), name="bom-explode"),
    path("work-orders/", WorkOrderListCreateView.as_view(), name="wo-list-create"),
    path("work-orders/<uuid:pk>/", WorkOrderDetailView.as_view(), name="wo-detail"),
    path("work-orders/<uuid:pk>/release/", WorkOrderReleaseView.as_view(), name="wo-release"),
    path("work-orders/<uuid:pk>/produce/", WorkOrderProduceView.as_view(), name="wo-produce"),
    path("work-orders/<uuid:pk>/complete/", WorkOrderCompleteView.as_view(), name="wo-complete"),
    path("work-orders/<uuid:pk>/cancel/", WorkOrderCancelView.as_view(), name="wo-cancel"),
    path("production-records/", ProductionRecordListView.as_view(), name="production-list"),
]
