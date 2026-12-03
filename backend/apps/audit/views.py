"""Thin read-only API views for querying the append-only audit log."""
from rest_framework import generics, serializers

from apps.accounts.permissions import RolePermission
from apps.accounts.roles import UserRole
from apps.audit.selectors import list_audit_logs
from apps.audit.serializers import AuditLogSerializer


class AuditFilterQuerySerializer(serializers.Serializer):
    """Validate optional filter parameters on audit log list queries."""

    action = serializers.CharField(max_length=100, required=False, allow_blank=False)
    target_type = serializers.CharField(max_length=64, required=False, allow_blank=False)
    actor_username = serializers.CharField(max_length=150, required=False, allow_blank=False)
    trace_id = serializers.CharField(max_length=64, required=False, allow_blank=False)


class AuditLogListView(generics.ListAPIView):
    """List append-only audit events (restricted to admin and manager roles)."""

    serializer_class = AuditLogSerializer
    permission_classes = [RolePermission]
    allowed_roles = (UserRole.ADMIN, UserRole.MANAGER)

    def get_queryset(self):
        filter_serializer = AuditFilterQuerySerializer(data=self.request.query_params)
        filter_serializer.is_valid(raise_exception=True)
        params = filter_serializer.validated_data
        return list_audit_logs(
            company_code=self.request.user.company_code,
            action=params.get("action"),
            target_type=params.get("target_type"),
            actor_username=params.get("actor_username"),
            trace_id=params.get("trace_id"),
        )


class AuditLogDetailView(generics.RetrieveAPIView):
    """Retrieve a single audit event within the caller's company scope."""

    serializer_class = AuditLogSerializer
    permission_classes = [RolePermission]
    allowed_roles = (UserRole.ADMIN, UserRole.MANAGER)

    def get_queryset(self):
        return list_audit_logs(company_code=self.request.user.company_code)
