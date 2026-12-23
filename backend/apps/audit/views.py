"""Thin read-only API views for querying the append-only audit log."""
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import RolePermission
from apps.accounts.roles import UserRole
from apps.audit.selectors import list_audit_logs
from apps.audit.serializers import AuditLogSerializer, EntityTimelineResponseSerializer
from apps.audit.services import TIMELINE_ALLOWED_TARGETS, get_entity_timeline


class AuditFilterQuerySerializer(serializers.Serializer):
    """Validate optional filter parameters on audit log list queries."""

    action = serializers.CharField(max_length=100, required=False, allow_blank=False)
    target_type = serializers.CharField(max_length=64, required=False, allow_blank=False)
    actor_username = serializers.CharField(max_length=150, required=False, allow_blank=False)
    trace_id = serializers.CharField(max_length=64, required=False, allow_blank=False)


class EntityTimelineQuerySerializer(serializers.Serializer):
    """Validate entity timeline lookup parameters."""

    target_type = serializers.ChoiceField(choices=TIMELINE_ALLOWED_TARGETS)
    target_id = serializers.UUIDField()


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


class AuditEntityTimelineView(APIView):
    """Object-scoped activity timeline returning sanitized diffs (empty list if unauthorized)."""

    permission_classes = [RolePermission]
    allowed_roles = tuple(UserRole.values)

    @extend_schema(
        parameters=[EntityTimelineQuerySerializer],
        responses=EntityTimelineResponseSerializer,
    )
    def get(self, request):
        query = EntityTimelineQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        results = get_entity_timeline(
            user=request.user,
            target_type=query.validated_data["target_type"],
            target_id=str(query.validated_data["target_id"]),
        )
        return Response({"results": results}, status=status.HTTP_200_OK)
