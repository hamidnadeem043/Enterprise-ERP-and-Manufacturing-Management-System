"""Read-only DRF serializers for audit logs."""
from rest_framework import serializers

from apps.audit.models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    """Serialized view of an immutable audit log entry."""

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "actor",
            "actor_username",
            "actor_role",
            "action",
            "target_type",
            "target_id",
            "before_values",
            "after_values",
            "ip_address",
            "trace_id",
            "company_code",
            "created_at",
        ]
        read_only_fields = fields


class EntityTimelineEntrySerializer(serializers.Serializer):
    """Sanitized activity timeline entry safe for detail views across operational roles."""

    id = serializers.UUIDField()
    actor_username = serializers.CharField()
    actor_role = serializers.CharField()
    action = serializers.CharField()
    target_type = serializers.CharField()
    target_id = serializers.CharField()
    before_values = serializers.DictField()
    after_values = serializers.DictField()
    trace_id = serializers.CharField()
    created_at = serializers.DateTimeField()


class EntityTimelineResponseSerializer(serializers.Serializer):
    """Envelope returned by entity-timeline endpoint (never leaks 403/404 hints)."""

    results = EntityTimelineEntrySerializer(many=True)
