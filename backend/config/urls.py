"""Root URL routing for the Enterprise ERP modular monolith."""
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from config.health import health_check, metrics_view

api_v1_patterns = [
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("accounts/", include("apps.accounts.urls")),
    path("sales/", include("apps.sales.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("procurement/", include("apps.procurement.urls")),
    path("manufacturing/", include("apps.manufacturing.urls")),
    path("finance/", include("apps.finance.urls")),
    path("workflow/", include("apps.workflow.urls")),
    path("audit/", include("apps.audit.urls")),
    path("reporting/", include("apps.reporting.urls")),
]

urlpatterns = [
    path("health", health_check, name="health"),
    path("metrics", metrics_view, name="metrics"),
    path("api/v1/", include((api_v1_patterns, "v1"), namespace="v1")),
]

handler404 = "config.exceptions.json_404_handler"
handler500 = "config.exceptions.json_500_handler"
