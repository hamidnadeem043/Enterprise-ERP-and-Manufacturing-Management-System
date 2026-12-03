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
