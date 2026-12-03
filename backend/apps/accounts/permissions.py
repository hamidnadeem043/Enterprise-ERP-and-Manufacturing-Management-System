"""Deny-by-default RBAC and object-level IDOR protection permission classes."""
from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.accounts.roles import UserRole


def _is_active_authenticated_user(user) -> bool:
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and getattr(user, "is_active", False)
        and not getattr(user, "is_locked", False)
    )


class RolePermission(BasePermission):
    """Deny-by-default role check. Views must explicitly declare allowed_roles."""

    def has_permission(self, request, view) -> bool:
        if not _is_active_authenticated_user(request.user):
            return False

        by_method = getattr(view, "allowed_roles_by_method", None)
        if by_method is not None:
            allowed = by_method.get(request.method)
        else:
            allowed = getattr(view, "allowed_roles", None)

        if not allowed:
            return False
        return request.user.role in allowed

    def has_object_permission(self, request, view, obj) -> bool:
        if not self.has_permission(request, view):
            return False
        obj_company = getattr(obj, "company_code", None)
        if obj_company is not None and obj_company != request.user.company_code:
            return False
        return True


class IsSelfOrAdminOrManager(BasePermission):
    """Object-level guard preventing IDOR on user records."""

    def has_permission(self, request, view) -> bool:
        if not _is_active_authenticated_user(request.user):
            return False
        if request.method in SAFE_METHODS:
            return request.user.role in UserRole.values
        return request.user.role == UserRole.ADMIN

    def has_object_permission(self, request, view, obj) -> bool:
        if not self.has_permission(request, view):
            return False
        if getattr(obj, "company_code", None) != request.user.company_code:
            return False
        if request.method in SAFE_METHODS:
            return (
                request.user.role in (UserRole.ADMIN, UserRole.MANAGER)
                or obj.id == request.user.id
            )
        return request.user.role == UserRole.ADMIN
