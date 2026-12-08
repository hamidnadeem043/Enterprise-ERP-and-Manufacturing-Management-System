"""Object-level and role-based permissions for the sales module."""
from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.accounts.permissions import _is_active_authenticated_user
from apps.accounts.roles import UserRole

SALES_ORDER_READ_ROLES = (
    UserRole.SALES,
    UserRole.WAREHOUSE,
    UserRole.FINANCE,
    UserRole.MANAGER,
    UserRole.ADMIN,
)
SALES_ORDER_WRITE_ROLES = (UserRole.SALES, UserRole.MANAGER, UserRole.ADMIN)
SALES_DISPATCH_ROLES = (UserRole.WAREHOUSE, UserRole.MANAGER, UserRole.ADMIN)


class SalesOrderObjectPermission(BasePermission):
    """Deny-by-default RBAC + object-level IDOR guard on SalesOrder."""

    def has_permission(self, request, view) -> bool:
        if not _is_active_authenticated_user(request.user):
            return False

        action = getattr(view, "sales_action", None)
        if action == "dispatch":
            return request.user.role in SALES_DISPATCH_ROLES
        if action in ("create", "reserve", "cancel"):
            return request.user.role in SALES_ORDER_WRITE_ROLES
        if request.method in SAFE_METHODS:
            return request.user.role in SALES_ORDER_READ_ROLES
        return False

    def has_object_permission(self, request, view, obj) -> bool:
        if not self.has_permission(request, view):
            return False
        if getattr(obj, "company_code", None) != request.user.company_code:
            return False

        # Sales reps may only view, reserve, or cancel their own orders.
        if request.user.role == UserRole.SALES:
            return obj.created_by_id == request.user.id
        return True
