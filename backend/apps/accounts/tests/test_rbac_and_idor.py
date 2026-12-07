"""RBAC role matrix, deny-by-default, and object-level IDOR tests."""
from django.core.cache import cache
import pytest
from rest_framework.response import Response
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.permissions import RolePermission
from apps.accounts.roles import UserRole
from apps.audit.services import record_audit_event

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def role_users(db):
    users = {}
    for role in UserRole.values:
        users[role] = User.objects.create_user(
            username=f"user_{role}",
            email=f"{role}@apex-erp.test",
            full_name=f"Role {role.capitalize()}",
            password=STRONG_PASSWORD,
            role=role,
        )
    return users


@pytest.mark.django_db
def test_unauthenticated_requests_denied_everywhere(role_users):
    client = APIClient()
    target_id = role_users[UserRole.SALES].id
    for url in (
        "/api/v1/accounts/me/",
        "/api/v1/accounts/users/",
        f"/api/v1/accounts/users/{target_id}/",
        "/api/v1/audit/logs/",
    ):
        resp = client.get(url)
        assert resp.status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize("role", UserRole.values)
def test_role_matrix_access_control(role_users, role):
    client = APIClient()
    actor = role_users[role]
    client.force_authenticate(user=actor)
    peer = role_users[UserRole.WAREHOUSE if role != UserRole.WAREHOUSE else UserRole.SALES]

    # /me/ allowed for all active authenticated roles.
    assert client.get("/api/v1/accounts/me/").status_code == 200

    # /users/ list allowed ONLY for admin & manager.
    list_status = client.get("/api/v1/accounts/users/").status_code
    assert list_status == (200 if role in (UserRole.ADMIN, UserRole.MANAGER) else 403)

    # /users/ POST allowed ONLY for admin.
    create_resp = client.post(
        "/api/v1/accounts/users/",
        {
            "username": f"created_by_{role}",
            "email": f"created_{role}@apex-erp.test",
            "full_name": "Synthetic Staff",
            "password": STRONG_PASSWORD,
            "role": UserRole.SALES,
        },
        format="json",
    )
    assert create_resp.status_code == (201 if role == UserRole.ADMIN else 403)

    # /users/<peer>/ PATCH allowed ONLY for admin.
    patch_resp = client.patch(
        f"/api/v1/accounts/users/{peer.id}/",
        {"role": UserRole.FINANCE},
        format="json",
    )
    assert patch_resp.status_code == (200 if role == UserRole.ADMIN else 403)

    # /audit/logs/ allowed ONLY for admin & manager.
    audit_status = client.get("/api/v1/audit/logs/").status_code
    assert audit_status == (200 if role in (UserRole.ADMIN, UserRole.MANAGER) else 403)


@pytest.mark.django_db
def test_idor_user_detail_and_company_isolation(role_users):
    sales_user = role_users[UserRole.SALES]
    finance_user = role_users[UserRole.FINANCE]
    admin_user = role_users[UserRole.ADMIN]

    other_company_user = User.objects.create_user(
        username="external_admin",
        email="ext@other-co.test",
        full_name="External Co",
        password=STRONG_PASSWORD,
        role=UserRole.ADMIN,
        company_code="OTHER_CO",
    )
    other_company_log = record_audit_event(
        action="accounts.user_created",
        target_type="accounts.User",
        target_id=str(other_company_user.id),
        actor=other_company_user,
        company_code="OTHER_CO",
    )

    client = APIClient()
    client.force_authenticate(user=sales_user)

    # Self read succeeds.
    assert client.get(f"/api/v1/accounts/users/{sales_user.id}/").status_code == 200
    # Horizontal IDOR attempt on peer user is blocked (403).
    assert client.get(f"/api/v1/accounts/users/{finance_user.id}/").status_code == 403
    # Self-escalation attempt via PATCH is blocked (403).
    assert (
        client.patch(
            f"/api/v1/accounts/users/{sales_user.id}/",
            {"role": UserRole.ADMIN},
            format="json",
        ).status_code
        == 403
    )

    # Cross-company IDOR attempt even by an ADMIN is blocked (404 out of company scope).
    client.force_authenticate(user=admin_user)
    assert client.get(f"/api/v1/accounts/users/{other_company_user.id}/").status_code == 404
    assert client.get(f"/api/v1/audit/logs/{other_company_log.id}/").status_code == 404


@pytest.mark.django_db
def test_admin_cannot_self_demote_or_self_deactivate(role_users):
    admin_user = role_users[UserRole.ADMIN]
    client = APIClient()
    client.force_authenticate(user=admin_user)

    demote = client.patch(
        f"/api/v1/accounts/users/{admin_user.id}/",
        {"role": UserRole.SALES},
        format="json",
    )
    assert demote.status_code == 400
    assert demote.json()["error"]["code"] == "validation_error"

    deactivate = client.patch(
        f"/api/v1/accounts/users/{admin_user.id}/",
        {"is_active": False},
        format="json",
    )
    assert deactivate.status_code == 400


@pytest.mark.django_db
def test_role_permission_denies_by_default_without_allowed_roles(role_users):
    class MisconfiguredView(APIView):
        permission_classes = [RolePermission]

        def get(self, request):
            return Response({"ok": True})

    factory = APIRequestFactory()
    request = factory.get("/misconfigured/")
    force_authenticate(request, user=role_users[UserRole.ADMIN])
    response = MisconfiguredView.as_view()(request)
    assert response.status_code == 403


@pytest.mark.django_db
def test_locked_user_blocked_by_permissions_and_admin_can_unlock(role_users):
    from datetime import timedelta
    from django.utils import timezone

    sales = role_users[UserRole.SALES]
    admin = role_users[UserRole.ADMIN]
    sales.locked_until = timezone.now() + timedelta(minutes=10)
    sales.failed_login_attempts = 5
    sales.save(update_fields=["locked_until", "failed_login_attempts"])

    client = APIClient()
    client.force_authenticate(user=sales)
    assert client.get("/api/v1/accounts/me/").status_code == 403

    client.force_authenticate(user=admin)
    unlock_resp = client.patch(
        f"/api/v1/accounts/users/{sales.id}/",
        {"unlock": True, "full_name": "Unlocked Sales"},
        format="json",
    )
    assert unlock_resp.status_code == 200
    assert unlock_resp.json()["is_locked"] is False
    assert unlock_resp.json()["full_name"] == "Unlocked Sales"

    client.force_authenticate(user=sales)
    sales.refresh_from_db()
    assert client.get("/api/v1/accounts/me/").status_code == 200


@pytest.mark.django_db
def test_explicit_admin_unlock_endpoint_and_audit(role_users):
    from datetime import timedelta
    from django.utils import timezone
    from apps.audit.models import AuditLog

    sales = role_users[UserRole.SALES]
    admin = role_users[UserRole.ADMIN]
    manager = role_users[UserRole.MANAGER]
    sales.locked_until = timezone.now() + timedelta(minutes=15)
    sales.failed_login_attempts = 5
    sales.save(update_fields=["locked_until", "failed_login_attempts"])

    client = APIClient()
    client.force_authenticate(user=manager)
    assert client.post(f"/api/v1/accounts/users/{sales.id}/unlock/").status_code == 403

    client.force_authenticate(user=admin)
    resp = client.post(f"/api/v1/accounts/users/{sales.id}/unlock/")
    assert resp.status_code == 200
    assert resp.json()["is_locked"] is False

    audit = AuditLog.objects.filter(
        action="accounts.user_unlocked",
        target_id=str(sales.id),
    ).first()
    assert audit is not None
    assert audit.actor_id == admin.id
    assert audit.before_values["failed_login_attempts"] == 5
    assert audit.after_values["failed_login_attempts"] == 0


@pytest.mark.django_db
def test_user_cannot_be_hard_deleted_and_deactivation_preserves_audit(role_users):
    from apps.accounts.models import UserDeletionForbiddenError
    from apps.audit.models import AuditLog

    admin = role_users[UserRole.ADMIN]
    sales = role_users[UserRole.SALES]
    prior_log = record_audit_event(
        action="auth.login_success",
        target_type="accounts.User",
        target_id=str(sales.id),
        actor=sales,
    )

    with pytest.raises(UserDeletionForbiddenError):
        sales.delete()
    with pytest.raises(UserDeletionForbiddenError):
        User.objects.filter(id=sales.id).delete()

    client = APIClient()
    client.force_authenticate(user=admin)
    resp = client.patch(
        f"/api/v1/accounts/users/{sales.id}/",
        {"is_active": False},
        format="json",
    )
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False
    assert AuditLog.objects.filter(id=prior_log.id, actor_id=sales.id).exists()
    assert AuditLog.objects.filter(
        action="accounts.user_updated",
        target_id=str(sales.id),
    ).exists()


@pytest.mark.django_db
def test_object_level_company_guard_on_permission_classes(role_users):
    from types import SimpleNamespace
    from apps.accounts.permissions import IsSelfOrAdminOrManager

    admin = role_users[UserRole.ADMIN]
    sales = role_users[UserRole.SALES]

    class DummyAdminView(APIView):
        allowed_roles = (UserRole.ADMIN,)

    factory = APIRequestFactory()
    req = factory.get("/dummy/")
    req.user = admin
    perm = RolePermission()
    assert (
        perm.has_object_permission(req, DummyAdminView(), SimpleNamespace(company_code="DEFAULT"))
        is True
    )
    assert (
        perm.has_object_permission(req, DummyAdminView(), SimpleNamespace(company_code="OTHER"))
        is False
    )

    req.user = sales
    assert (
        perm.has_object_permission(req, DummyAdminView(), SimpleNamespace(company_code="DEFAULT"))
        is False
    )

    self_perm = IsSelfOrAdminOrManager()
    assert (
        self_perm.has_object_permission(
            req, DummyAdminView(), SimpleNamespace(id=sales.id, company_code="OTHER")
        )
        is False
    )
    req.user = SimpleNamespace(is_authenticated=False)
    assert self_perm.has_object_permission(req, DummyAdminView(), sales) is False
