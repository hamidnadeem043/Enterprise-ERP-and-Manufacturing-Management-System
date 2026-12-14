"""Role-based and company-scoped permissions for manufacturing."""
from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.accounts.permissions import _is_active_authenticated_user
from apps.accounts.roles import UserRole

MANUFACTURING_READ_ROLES = (
    UserRole.PRODUCTION,
    UserRole.WAREHOUSE,
    UserRole.PROCUREMENT,
    UserRole.FINANCE,
    UserRole.MANAGER,
    UserRole.ADMIN,
)
MANUFACTURING_WRITE_ROLES = (UserRole.PRODUCTION, UserRole.MANAGER, UserRole.ADMIN)


class ManufacturingPermission(BasePermission):
    """Deny-by-default RBAC and company-scope guard for manufacturing endpoints."""

    def has_permission(self, request, view) -> bool:
        if not _is_active_authenticated_user(request.user):
            return False
        action = getattr(view, "mfg_action", None)
        if action == "write":
            return request.user.role in MANUFACTURING_WRITE_ROLES
        if request.method in SAFE_METHODS:
            return request.user.role in MANUFACTURING_READ_ROLES
        return False

    def has_object_permission(self, request, view, obj) -> bool:
        if not self.has_permission(request, view):
            return False
        return getattr(obj, "company_code", None) == request.user.company_code
