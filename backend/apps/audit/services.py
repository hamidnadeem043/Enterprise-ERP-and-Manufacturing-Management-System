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


TIMELINE_ALLOWED_TARGETS = (
    "sales.SalesOrder",
    "inventory.Product",
    "inventory.StockBalance",
    "procurement.PurchaseRequisition",
    "procurement.PurchaseOrder",
    "manufacturing.WorkOrder",
    "manufacturing.BillOfMaterials",
    "finance.Invoice",
    "finance.JournalEntry",
    "finance.AccountingPeriod",
)

_FINANCE_VALUE_KEYS = frozenset(
    {
        "subtotal_amount",
        "tax_amount",
        "total_amount",
        "amount",
        "amount_paid",
        "invoice_amount_paid",
        "invoice_balance_due",
        "invoice_number",
        "void_journal_entry_id",
        "payment_number",
    }
)


def _can_user_read_timeline_target(*, user, target_type: str, target_id: str) -> bool:
    """Enforce exact module RBAC + company scope + object-level ownership checks."""
    from apps.accounts.roles import UserRole
    from apps.finance.permissions import FINANCE_READ_ROLES
    from apps.finance.selectors import list_accounting_periods, list_invoices, list_journal_entries
    from apps.inventory.selectors import list_products, list_stock_balances
    from apps.manufacturing.permissions import MANUFACTURING_READ_ROLES
    from apps.manufacturing.selectors import list_boms, list_work_orders
    from apps.procurement.permissions import PO_READ_ROLES, REQUISITION_READ_ROLES
    from apps.procurement.selectors import list_purchase_orders, list_requisitions
    from apps.sales.permissions import SALES_ORDER_READ_ROLES
    from apps.sales.selectors import list_sales_orders_for_company

    company = user.company_code
    role = user.role

    if target_type == "sales.SalesOrder":
        if role not in SALES_ORDER_READ_ROLES:
            return False
        order = list_sales_orders_for_company(company_code=company).filter(pk=target_id).first()
        if order is None:
            return False
        if role == UserRole.SALES:
            return order.created_by_id == user.id
        return True

    if target_type == "inventory.Product":
        return list_products(company_code=company).filter(pk=target_id).exists()

    if target_type == "inventory.StockBalance":
        return list_stock_balances(company_code=company).filter(pk=target_id).exists()

    if target_type == "procurement.PurchaseRequisition":
        if role not in REQUISITION_READ_ROLES:
            return False
        return list_requisitions(company_code=company).filter(pk=target_id).exists()

    if target_type == "procurement.PurchaseOrder":
        if role not in PO_READ_ROLES:
            return False
        return list_purchase_orders(company_code=company).filter(pk=target_id).exists()

    if target_type == "manufacturing.WorkOrder":
        if role not in MANUFACTURING_READ_ROLES:
            return False
        return list_work_orders(company_code=company).filter(pk=target_id).exists()

    if target_type == "manufacturing.BillOfMaterials":
        if role not in MANUFACTURING_READ_ROLES:
            return False
        return list_boms(company_code=company).filter(pk=target_id).exists()

    if target_type in ("finance.Invoice", "finance.JournalEntry", "finance.AccountingPeriod"):
        if role not in FINANCE_READ_ROLES:
            return False
        if target_type == "finance.Invoice":
            return list_invoices(company_code=company).filter(pk=target_id).exists()
        if target_type == "finance.JournalEntry":
            return list_journal_entries(company_code=company).filter(pk=target_id).exists()
        return list_accounting_periods(company_code=company).filter(pk=target_id).exists()

    return False


def _sanitize_timeline_dict(*, data: Any, role: str) -> Any:
    """Redact cost, price, and role-disallowed financial/partner fields recursively."""
    from apps.finance.permissions import FINANCE_READ_ROLES
    from apps.procurement.permissions import SUPPLIER_READ_ROLES
    from apps.sales.views import CUSTOMER_READ_ROLES

    if isinstance(data, dict):
        cleaned = {}
        for key, value in data.items():
            key_lower = str(key).lower()
            if "cost" in key_lower or "price" in key_lower:
                cleaned[key] = "[REDACTED]"
                continue
            if key_lower in _FINANCE_VALUE_KEYS and role not in FINANCE_READ_ROLES:
                cleaned[key] = "[REDACTED]"
                continue
            if key_lower == "supplier_code" and role not in SUPPLIER_READ_ROLES:
                cleaned[key] = "[REDACTED]"
                continue
            if key_lower == "customer_code" and role not in CUSTOMER_READ_ROLES:
                cleaned[key] = "[REDACTED]"
                continue
            cleaned[key] = _sanitize_timeline_dict(data=value, role=role)
        return cleaned
    if isinstance(data, list):
        return [_sanitize_timeline_dict(data=item, role=role) for item in data]
    return data


def get_entity_timeline(*, user, target_type: str, target_id: str) -> list[dict]:
    """Return sanitized AuditLog timeline if caller can read target; else return empty list."""
    if not _can_user_read_timeline_target(
        user=user,
        target_type=target_type,
        target_id=target_id,
    ):
        return []

    entries = AuditLog.objects.filter(
        company_code=user.company_code,
        target_type=target_type,
        target_id=target_id,
    ).order_by("-created_at")[:50]

    return [
        {
            "id": entry.id,
            "actor_username": entry.actor_username,
            "actor_role": entry.actor_role,
            "action": entry.action,
            "target_type": entry.target_type,
            "target_id": entry.target_id,
            "before_values": _sanitize_timeline_dict(
                data=entry.before_values or {}, role=user.role
            ),
            "after_values": _sanitize_timeline_dict(
                data=entry.after_values or {}, role=user.role
            ),
            "trace_id": entry.trace_id,
            "created_at": entry.created_at,
        }
        for entry in entries
    ]
