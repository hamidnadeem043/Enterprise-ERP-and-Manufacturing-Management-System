"""Role-based and company-scoped permissions for procurement."""
from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.accounts.permissions import _is_active_authenticated_user
from apps.accounts.roles import UserRole

SUPPLIER_READ_ROLES = (
    UserRole.PROCUREMENT,
    UserRole.WAREHOUSE,
    UserRole.FINANCE,
    UserRole.MANAGER,
    UserRole.ADMIN,
)
REQUISITION_READ_ROLES = (
    UserRole.PROCUREMENT,
    UserRole.PRODUCTION,
    UserRole.WAREHOUSE,
    UserRole.FINANCE,
    UserRole.MANAGER,
    UserRole.ADMIN,
)
PO_READ_ROLES = (
    UserRole.PROCUREMENT,
    UserRole.WAREHOUSE,
    UserRole.FINANCE,
    UserRole.MANAGER,
    UserRole.ADMIN,
)
PROCUREMENT_WRITE_ROLES = (UserRole.PROCUREMENT, UserRole.MANAGER, UserRole.ADMIN)
RECEIPT_WRITE_ROLES = (UserRole.WAREHOUSE, UserRole.MANAGER, UserRole.ADMIN)


class ProcurementPermission(BasePermission):
    """Deny-by-default RBAC and company-scope guard for procurement endpoints."""

    def has_permission(self, request, view) -> bool:
        if not _is_active_authenticated_user(request.user):
            return False

        action = getattr(view, "procurement_action", None)
        resource = getattr(view, "procurement_resource", None)

        if action == "receive":
            return request.user.role in RECEIPT_WRITE_ROLES
        if action in (
            "supplier_write",
            "requisition_write",
            "requisition_review",
            "po_write",
            "po_issue",
        ):
            return request.user.role in PROCUREMENT_WRITE_ROLES

        if request.method in SAFE_METHODS:
            if resource == "supplier":
                return request.user.role in SUPPLIER_READ_ROLES
            if resource == "requisition":
                return request.user.role in REQUISITION_READ_ROLES
            if resource in ("po", "receipt"):
                return request.user.role in PO_READ_ROLES
        return False

    def has_object_permission(self, request, view, obj) -> bool:
        if not self.has_permission(request, view):
            return False
        if getattr(obj, "company_code", None) != request.user.company_code:
            return False
        return True
