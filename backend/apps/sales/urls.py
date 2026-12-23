"""URL routing for sales under /api/v1/sales/."""
from django.urls import path

from apps.sales.views import (
    CustomerDetailView,
    CustomerListCreateView,
    SalesOrderCancelView,
    SalesOrderDetailView,
    SalesOrderDispatchView,
    SalesOrderLifecycleView,
    SalesOrderListCreateView,
    SalesOrderReserveView,
)

app_name = "sales"

urlpatterns = [
    path("customers/", CustomerListCreateView.as_view(), name="customer-list-create"),
    path("customers/<uuid:pk>/", CustomerDetailView.as_view(), name="customer-detail"),
    path("orders/", SalesOrderListCreateView.as_view(), name="order-list-create"),
    path("orders/<uuid:pk>/", SalesOrderDetailView.as_view(), name="order-detail"),
    path(
        "orders/<uuid:pk>/lifecycle/",
        SalesOrderLifecycleView.as_view(),
        name="order-lifecycle",
    ),
    path("orders/<uuid:pk>/reserve/", SalesOrderReserveView.as_view(), name="order-reserve"),
    path("orders/<uuid:pk>/cancel/", SalesOrderCancelView.as_view(), name="order-cancel"),
    path("orders/<uuid:pk>/dispatch/", SalesOrderDispatchView.as_view(), name="order-dispatch"),
]
