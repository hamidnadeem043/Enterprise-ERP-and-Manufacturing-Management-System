"""URL routing for reporting under /api/v1/reporting/."""
from django.urls import path

from apps.reporting.views import DashboardView, GlobalSearchView

app_name = "reporting"

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("search/", GlobalSearchView.as_view(), name="search"),
]
