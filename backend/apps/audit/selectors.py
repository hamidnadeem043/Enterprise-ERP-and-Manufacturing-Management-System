"""Read-only query helpers for audit logs."""
from django.db.models import QuerySet

from apps.audit.models import AuditLog


def list_audit_logs(
    *,
    company_code: str = "DEFAULT",
    action: str | None = None,
    target_type: str | None = None,
    actor_username: str | None = None,
    trace_id: str | None = None,
) -> QuerySet[AuditLog]:
    """Return filtered, read-only audit log entries scoped to the given company."""
    qs = AuditLog.objects.filter(company_code=company_code)
    if action:
        qs = qs.filter(action=action)
    if target_type:
        qs = qs.filter(target_type=target_type)
    if actor_username:
        qs = qs.filter(actor_username=actor_username)
    if trace_id:
        qs = qs.filter(trace_id=trace_id)
    return qs
