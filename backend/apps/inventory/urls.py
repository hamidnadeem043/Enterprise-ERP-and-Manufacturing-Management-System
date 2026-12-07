"""URL routing for inventory under /api/v1/inventory/."""
from django.urls import path

from apps.inventory.views import (
    InventoryTransactionListView,
    ProductDetailView,
    ProductListCreateView,
    StockAdjustmentView,
    StockBalanceListView,
    StockReceiptView,
    WarehouseDetailView,
    WarehouseListCreateView,
)

app_name = "inventory"

urlpatterns = [
    path("warehouses/", WarehouseListCreateView.as_view(), name="warehouse-list-create"),
    path("warehouses/<uuid:pk>/", WarehouseDetailView.as_view(), name="warehouse-detail"),
    path("products/", ProductListCreateView.as_view(), name="product-list-create"),
    path("products/<uuid:pk>/", ProductDetailView.as_view(), name="product-detail"),
    path("stock/", StockBalanceListView.as_view(), name="stock-list"),
    path("transactions/", InventoryTransactionListView.as_view(), name="transaction-list"),
    path("receipts/", StockReceiptView.as_view(), name="stock-receipt"),
    path("adjustments/", StockAdjustmentView.as_view(), name="stock-adjustment"),
]
