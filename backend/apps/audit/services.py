"""Public service-layer functions for recording append-only audit events."""
import ipaddress
from typing import Any

from django.http import HttpRequest

from apps.audit.models import AuditLog
from config.logging import get_trace_id, redact_sensitive


def extract_client_ip(request: HttpRequest | None) -> str | None:
    """Safely extract and validate the client IP from request metadata."""
    if request is None:
        return None
    raw_ip = (request.META.get("REMOTE_ADDR") or "").strip()
    if not raw_ip:
        return None
    try:
        return str(ipaddress.ip_address(raw_ip))
    except ValueError:
        return None


def record_audit_event(
    *,
    action: str,
    target_type: str,
    target_id: str = "",
    actor: Any = None,
    actor_username: str = "",
    actor_role: str = "",
    before_values: dict[str, Any] | None = None,
    after_values: dict[str, Any] | None = None,
    request: HttpRequest | None = None,
    company_code: str = "DEFAULT",
) -> AuditLog:
    """Create an immutable audit log entry with automatic secret redaction and trace ID."""
    resolved_username = actor_username
    resolved_role = actor_role
    resolved_actor = None

    if actor is not None and getattr(actor, "is_authenticated", False):
        resolved_actor = actor
        resolved_username = resolved_username or getattr(actor, "username", "")
        resolved_role = resolved_role or getattr(actor, "role", "")

    user_agent = ""
    if request is not None:
        user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:256]

    return AuditLog.objects.create(
        actor=resolved_actor,
        actor_username=resolved_username[:150],
        actor_role=resolved_role[:32],
        action=action[:100],
        target_type=target_type[:64],
        target_id=str(target_id)[:64],
        before_values=redact_sensitive(before_values or {}),
        after_values=redact_sensitive(after_values or {}),
        ip_address=extract_client_ip(request),
        user_agent=user_agent,
        trace_id=get_trace_id(),
        company_code=company_code,
    )
