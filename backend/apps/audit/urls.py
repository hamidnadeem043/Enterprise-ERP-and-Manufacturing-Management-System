"""URL routing for audit under /api/v1/audit/."""
from django.urls import path

from apps.audit.views import AuditEntityTimelineView, AuditLogDetailView, AuditLogListView

app_name = "audit"

urlpatterns = [
    path("logs/", AuditLogListView.as_view(), name="log-list"),
    path("logs/<uuid:pk>/", AuditLogDetailView.as_view(), name="log-detail"),
    path("entity-timeline/", AuditEntityTimelineView.as_view(), name="entity-timeline"),
]
