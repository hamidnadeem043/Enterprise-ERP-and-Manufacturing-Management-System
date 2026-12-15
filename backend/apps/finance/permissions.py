"""Role-based and company-scoped permissions for finance endpoints."""
from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.accounts.permissions import _is_active_authenticated_user
from apps.accounts.roles import UserRole

FINANCE_READ_ROLES = (UserRole.FINANCE, UserRole.MANAGER, UserRole.ADMIN)
FINANCE_WRITE_ROLES = (UserRole.FINANCE, UserRole.MANAGER)
FINANCE_PERIOD_ROLES = (UserRole.FINANCE, UserRole.MANAGER)
FINANCE_APPROVE_ROLES = (UserRole.MANAGER, UserRole.FINANCE)


class FinancePermission(BasePermission):
    """Deny-by-default RBAC and company-scope guard for finance endpoints."""

    def has_permission(self, request, view) -> bool:
        if not _is_active_authenticated_user(request.user):
            return False
        action = getattr(view, "finance_action", None)
        if action == "period_manage":
            return request.user.role in FINANCE_PERIOD_ROLES
        if action == "approve":
            return request.user.role in FINANCE_APPROVE_ROLES
        if action == "write":
            return request.user.role in FINANCE_WRITE_ROLES
        if request.method in SAFE_METHODS:
            return request.user.role in FINANCE_READ_ROLES
        return False

    def has_object_permission(self, request, view, obj) -> bool:
        if not self.has_permission(request, view):
            return False
        return getattr(obj, "company_code", None) == request.user.company_code
