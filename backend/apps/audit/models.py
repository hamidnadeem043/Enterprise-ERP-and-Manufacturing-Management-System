"""Append-only audit log models for security and business-critical events."""
import uuid

from django.conf import settings
from django.db import models


class AuditImmutabilityError(PermissionError):
    """Raised when attempting to update or delete an append-only audit log row."""


class ImmutableAuditQuerySet(models.QuerySet):
    """Block bulk ORM updates and deletes on AuditLog."""

    def update(self, **kwargs):
        raise AuditImmutabilityError("AuditLog records are append-only and cannot be updated.")

    def delete(self):
        raise AuditImmutabilityError("AuditLog records are append-only and cannot be deleted.")


class AuditLogManager(models.Manager.from_queryset(ImmutableAuditQuerySet)):
    """Manager enforcing append-only semantics."""


class AuditLog(models.Model):
    """Immutable record of who performed what action, when, from where, and what changed."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    actor_username = models.CharField(max_length=150, blank=True, default="")
    actor_role = models.CharField(max_length=32, blank=True, default="")
    action = models.CharField(max_length=100, db_index=True)
    target_type = models.CharField(max_length=64, db_index=True)
    target_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    before_values = models.JSONField(default=dict, blank=True)
    after_values = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=256, blank=True, default="")
    trace_id = models.CharField(max_length=64, db_index=True, default="-")
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = AuditLogManager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["target_type", "target_id"]),
            models.Index(fields=["action", "created_at"]),
            models.Index(fields=["company_code", "created_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AuditImmutabilityError(
                "AuditLog records are append-only and cannot be updated."
            )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditImmutabilityError("AuditLog records are append-only and cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.action} ({self.target_type}:{self.target_id})"
