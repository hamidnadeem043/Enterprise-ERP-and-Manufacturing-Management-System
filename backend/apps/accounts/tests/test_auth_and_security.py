"""Security tests for JWT cookies, CSRF protection, rotation, Argon2, throttling, and lockout."""
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def active_user(db):
    return User.objects.create_user(
        username="planner_one",
        email="planner1@apex-erp.test",
        full_name="Amina Tariq",
        password=STRONG_PASSWORD,
        role=UserRole.PRODUCTION,
    )


@pytest.mark.django_db
def test_argon2_password_hashing_and_validation(active_user):
    assert active_user.password.startswith("argon2$")
    with pytest.raises(Exception):
        User.objects.create_user(
            username="weak_user",
            email="weak@apex-erp.test",
            full_name="Weak Password",
            password="short",
            role=UserRole.SALES,
        )


@pytest.mark.django_db
def test_login_issues_memory_access_and_httponly_refresh_cookie(active_user):
    client = APIClient()
    response = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": STRONG_PASSWORD},
        format="json",
    )
    assert response.status_code == 200
    body = response.json()
    assert "access" in body
    assert "refresh" not in body
    assert "csrf_token" in body
    assert body["user"]["username"] == "planner_one"
    assert "password" not in body["user"]

    refresh_cookie = response.cookies[settings.JWT_REFRESH_COOKIE_NAME]
    assert refresh_cookie["httponly"] is True
    assert refresh_cookie["path"] == settings.JWT_REFRESH_COOKIE_PATH
    assert refresh_cookie.value


def test_production_cookie_security_flags():
    import json
    import os
    import subprocess
    import sys

    env = os.environ.copy()
    env.update(
        {
            "DJANGO_SECRET_KEY": "x" * 64,
            "JWT_SIGNING_KEY": "y" * 64,
            "POSTGRES_APP_PASSWORD": "z" * 32,
            "DJANGO_ALLOWED_HOSTS": "erp.example.com",
            "METRICS_AUTH_TOKEN": "m" * 32,
        }
    )
    script = (
        "import json; from config.settings import prod; "
        "print(json.dumps({"
        "'debug': prod.DEBUG, "
        "'cookie_secure': prod.JWT_REFRESH_COOKIE_SECURE, "
        "'cookie_httponly': prod.JWT_REFRESH_COOKIE_HTTPONLY, "
        "'cookie_samesite': prod.JWT_REFRESH_COOKIE_SAMESITE, "
        "'ssl_redirect': prod.SECURE_SSL_REDIRECT, "
        "'hsts': prod.SECURE_HSTS_SECONDS"
        "}))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    flags = json.loads(proc.stdout)
    assert flags == {
        "debug": False,
        "cookie_secure": True,
        "cookie_httponly": True,
        "cookie_samesite": "Strict",
        "ssl_redirect": True,
        "hsts": 31536000,
    }


@pytest.mark.django_db
def test_refresh_requires_csrf_rotates_and_blacklists_old_token(active_user):
    client = APIClient(enforce_csrf_checks=True)

    login_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": STRONG_PASSWORD},
        format="json",
    )
    assert login_resp.status_code == 200
    first_refresh = login_resp.cookies[settings.JWT_REFRESH_COOKIE_NAME].value
    csrf_token = login_resp.json()["csrf_token"]

    # Missing CSRF header must be blocked with 403.
    no_csrf_resp = client.post("/api/v1/accounts/auth/refresh/", {}, format="json")
    assert no_csrf_resp.status_code == 403

    # Valid CSRF header rotates refresh token and returns new access token.
    refresh_resp = client.post(
        "/api/v1/accounts/auth/refresh/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )
    assert refresh_resp.status_code == 200
    assert "access" in refresh_resp.json()
    assert "refresh" not in refresh_resp.json()
    second_refresh = refresh_resp.cookies[settings.JWT_REFRESH_COOKIE_NAME].value
    assert second_refresh != first_refresh

    # Replaying the old (rotated & blacklisted) refresh cookie must fail with 401.
    client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = first_refresh
    replay_resp = client.post(
        "/api/v1/accounts/auth/refresh/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )
    assert replay_resp.status_code == 401
    assert AuditLog.objects.filter(action="auth.refresh_failed").exists()


@pytest.mark.django_db
def test_logout_requires_auth_and_csrf_and_blacklists_refresh(active_user):
    client = APIClient(enforce_csrf_checks=True)

    # Unauthenticated logout fails (401/403).
    unauth = client.post("/api/v1/accounts/auth/logout/", {}, format="json")
    assert unauth.status_code in (401, 403)

    login_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": STRONG_PASSWORD},
        format="json",
    )
    access = login_resp.json()["access"]
    csrf_token = login_resp.json()["csrf_token"]
    refresh_value = login_resp.cookies[settings.JWT_REFRESH_COOKIE_NAME].value

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    # Missing CSRF token -> 403.
    no_csrf = client.post("/api/v1/accounts/auth/logout/", {}, format="json")
    assert no_csrf.status_code == 403

    # Valid logout -> 200, cookie cleared, refresh blacklisted.
    logout_resp = client.post(
        "/api/v1/accounts/auth/logout/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )
    assert logout_resp.status_code == 200
    assert AuditLog.objects.filter(action="auth.logout", target_id=str(active_user.id)).exists()

    # Reusing the blacklisted refresh token must fail.
    client.credentials()
    client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = refresh_value
    reuse = client.post(
        "/api/v1/accounts/auth/refresh/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )
    assert reuse.status_code == 401


@pytest.mark.django_db
def test_login_rate_limiting_enforced(active_user):
    client = APIClient()
    for _ in range(5):
        resp = client.post(
            "/api/v1/accounts/auth/login/",
            {"username": "planner_one", "password": "WrongPassword!123"},
            format="json",
        )
        assert resp.status_code == 401

    throttled = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": "WrongPassword!123"},
        format="json",
    )
    assert throttled.status_code == 429


@pytest.mark.django_db
@override_settings(
    REST_FRAMEWORK={
        "DEFAULT_AUTHENTICATION_CLASSES": (
            "rest_framework_simplejwt.authentication.JWTAuthentication",
        ),
        "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
        "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
        "EXCEPTION_HANDLER": "config.exceptions.custom_exception_handler",
        "DEFAULT_THROTTLE_CLASSES": (),
        "DEFAULT_THROTTLE_RATES": {
            "anon": "1000/minute",
            "user": "1000/minute",
            "login": "100/minute",
        },
    }
)
def test_account_lockout_and_no_username_enumeration(active_user):
    client = APIClient()

    # Unknown username returns same generic 401 as wrong password.
    unknown_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "nonexistent_person", "password": "WrongPassword!123"},
        format="json",
    )
    wrong_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": "WrongPassword!123"},
        format="json",
    )
    assert unknown_resp.status_code == wrong_resp.status_code == 401
    assert unknown_resp.json()["error"]["message"] == wrong_resp.json()["error"]["message"]

    # 4 more wrong passwords (total 5) trigger lockout.
    for _ in range(4):
        resp = client.post(
            "/api/v1/accounts/auth/login/",
            {"username": "planner_one", "password": "WrongPassword!123"},
            format="json",
        )
        assert resp.status_code == 401

    active_user.refresh_from_db()
    assert active_user.is_locked is True
    assert AuditLog.objects.filter(
        action="auth.account_locked",
        target_id=str(active_user.id),
    ).exists()

    # Even with the CORRECT password, locked account is rejected with 423.
    locked_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": STRONG_PASSWORD},
        format="json",
    )
    assert locked_resp.status_code == 423
    assert locked_resp.json()["error"]["code"] == "account_locked"

    # Once lockout expires, valid login succeeds and resets counters.
    active_user.locked_until = timezone.now() - timedelta(seconds=1)
    active_user.save(update_fields=["locked_until"])
    ok_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": STRONG_PASSWORD},
        format="json",
    )
    assert ok_resp.status_code == 200
    active_user.refresh_from_db()
    assert active_user.failed_login_attempts == 0
    assert active_user.locked_until is None


@pytest.mark.django_db
def test_csrf_endpoint_inactive_login_missing_refresh_and_password_change(active_user):
    client = APIClient(enforce_csrf_checks=True)

    # CSRF endpoint issues token & cookie.
    csrf_resp = client.get("/api/v1/accounts/auth/csrf/")
    assert csrf_resp.status_code == 200
    csrf_token = csrf_resp.json()["csrf_token"]

    # Refresh with missing cookie fails with 401.
    no_cookie = client.post(
        "/api/v1/accounts/auth/refresh/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=csrf_token,
    )
    assert no_cookie.status_code == 401

    # Login and change password.
    login_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": STRONG_PASSWORD},
        format="json",
    )
    access = login_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    wrong_pw = client.post(
        "/api/v1/accounts/me/password/",
        {"current_password": "WrongPassword!123", "new_password": "NewStrong!Password#2026"},
        format="json",
    )
    assert wrong_pw.status_code == 400

    weak_pw = client.post(
        "/api/v1/accounts/me/password/",
        {"current_password": STRONG_PASSWORD, "new_password": "password12345"},
        format="json",
    )
    assert weak_pw.status_code == 400

    ok_pw = client.post(
        "/api/v1/accounts/me/password/",
        {"current_password": STRONG_PASSWORD, "new_password": "NewStrong!Password#2026"},
        format="json",
    )
    assert ok_pw.status_code == 200
    assert AuditLog.objects.filter(
        action="accounts.password_changed",
        target_id=str(active_user.id),
    ).exists()

    # Inactive users cannot log in or refresh.
    active_user.is_active = False
    active_user.save(update_fields=["is_active"])
    inactive_login = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": "NewStrong!Password#2026"},
        format="json",
    )
    assert inactive_login.status_code == 401

    inactive_refresh = client.post(
        "/api/v1/accounts/auth/refresh/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=login_resp.json()["csrf_token"],
    )
    assert inactive_refresh.status_code == 401


@pytest.mark.django_db
def test_session_check_non_mutating_no_info_leak_and_throttled(active_user):
    client = APIClient()

    # 1. No cookie -> 200 {"authenticated": False} (no 401 console noise)
    no_cookie = client.get("/api/v1/accounts/auth/session/")
    assert no_cookie.status_code == 200
    assert no_cookie.json() == {"authenticated": False}

    # 2. Malformed/invalid cookie -> identical 200 {"authenticated": False} (zero leak)
    client.cookies[settings.JWT_REFRESH_COOKIE_NAME] = "not-a-valid-jwt"
    bad_cookie = client.get("/api/v1/accounts/auth/session/")
    assert bad_cookie.status_code == 200
    assert bad_cookie.json() == {"authenticated": False}

    # 3. Valid login -> 200 {"authenticated": True}, does NOT blacklist/rotate cookie
    login_resp = client.post(
        "/api/v1/accounts/auth/login/",
        {"username": "planner_one", "password": STRONG_PASSWORD},
        format="json",
    )
    assert login_resp.status_code == 200
    csrf_tok = login_resp.json()["csrf_token"]

    sess_ok = client.get("/api/v1/accounts/auth/session/")
    assert sess_ok.status_code == 200
    assert sess_ok.json() == {"authenticated": True}

    # Refresh still works with the exact cookie checked above (not blacklisted)
    refresh_ok = client.post(
        "/api/v1/accounts/auth/refresh/",
        {},
        format="json",
        HTTP_X_CSRFTOKEN=csrf_tok,
    )
    assert refresh_ok.status_code == 200

    # 4. Deactivated user -> 200 {"authenticated": False}
    active_user.is_active = False
    active_user.save(update_fields=["is_active"])
    sess_inactive = client.get("/api/v1/accounts/auth/session/")
    assert sess_inactive.status_code == 200
    assert sess_inactive.json() == {"authenticated": False}

    # 5. Locked user -> 200 {"authenticated": False}
    active_user.is_active = True
    active_user.locked_until = timezone.now() + timedelta(minutes=15)
    active_user.save(update_fields=["is_active", "locked_until"])
    sess_locked = client.get("/api/v1/accounts/auth/session/")
    assert sess_locked.status_code == 200
    assert sess_locked.json() == {"authenticated": False}

    # 6. Rate limiting (session throttle)
    with override_settings(
        REST_FRAMEWORK={
            **settings.REST_FRAMEWORK,
            "DEFAULT_THROTTLE_RATES": {
                **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
                "session": "3/minute",
            },
        }
    ):
        cache.clear()
        for _ in range(3):
            assert client.get("/api/v1/accounts/auth/session/").status_code == 200
        throttled = client.get("/api/v1/accounts/auth/session/")
        assert throttled.status_code == 429
