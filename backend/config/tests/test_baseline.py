"""Baseline Phase 1 verification tests for configuration, security, and endpoints."""
import json
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import override_settings
import pytest

from config.logging import StructuredJsonFormatter, redact_sensitive


@pytest.mark.django_db
def test_health_endpoint_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert "X-Trace-Id" in response.headers
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]


def test_metrics_endpoint_requires_bearer_token_when_configured(client):
    with override_settings(METRICS_AUTH_TOKEN="test-metrics-secret-value"):
        unauth = client.get("/metrics")
        assert unauth.status_code == 401

        wrong = client.get("/metrics", HTTP_AUTHORIZATION="Bearer wrong-token")
        assert wrong.status_code == 403

        ok = client.get("/metrics", HTTP_AUTHORIZATION="Bearer test-metrics-secret-value")
        assert ok.status_code == 200


def test_unknown_route_returns_safe_json_404_with_trace_id(client):
    response = client.get("/api/v1/nonexistent-endpoint/")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["trace_id"] == response.headers["X-Trace-Id"]


def test_openapi_schema_endpoint_generates_valid_spec(client):
    response = client.get("/api/v1/schema/?format=json")
    assert response.status_code == 200
    spec = response.json()
    assert spec["info"]["title"] == "Enterprise ERP & Manufacturing Management API"
    assert spec["openapi"].startswith("3.")


def test_security_defaults_enforced():
    assert settings.DEBUG is False
    assert settings.CORS_ALLOW_ALL_ORIGINS is False
    assert settings.FILE_UPLOAD_MAX_MEMORY_SIZE == 0
    assert settings.PASSWORD_HASHERS[0].endswith("Argon2PasswordHasher")
    assert "rest_framework.permissions.IsAuthenticated" in (
        settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]
    )


def test_structured_json_formatter_redacts_secrets():
    payload = redact_sensitive(
        {"username": "planner", "password": "plain-password", "nested": {"jwt": "abc.def.ghi"}}
    )
    assert payload["username"] == "planner"
    assert payload["password"] == "[REDACTED]"
    assert payload["nested"]["jwt"] == "[REDACTED]"

    formatter = StructuredJsonFormatter()
    record = logging.LogRecord(
        name="erp.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="login_attempt",
        args=(),
        exc_info=None,
    )
    record.password = "should-not-leak"
    formatted = json.loads(formatter.format(record))
    assert formatted["extra"]["password"] == "[REDACTED]"


def test_all_nine_domain_apps_registered():
    expected = {
        "apps.accounts",
        "apps.sales",
        "apps.inventory",
        "apps.procurement",
        "apps.manufacturing",
        "apps.finance",
        "apps.workflow",
        "apps.audit",
        "apps.reporting",
    }
    from django.apps import apps

    installed_names = {cfg.name for cfg in apps.get_app_configs()}
    assert expected.issubset(installed_names)


@pytest.mark.postgres
@pytest.mark.django_db
def test_postgresql_select_for_update_supported():
    """Prove the test suite is running on PostgreSQL 16 with real row locking."""
    assert connection.vendor == "postgresql"
    assert connection.features.has_select_for_update is True
    user_model = get_user_model()
    qs = user_model.objects.select_for_update()
    assert "FOR UPDATE" in str(qs.query)
    with transaction.atomic():
        list(qs[:1])


def test_database_outage_returns_clean_json_503_with_trace_id(client, monkeypatch):
    """Simulate a database OperationalError inside DRF and verify clean 503 JSON + trace ID."""
    from django.db import OperationalError
    from apps.accounts.models import User
    from apps.accounts.roles import UserRole

    fake_user = User(username="db_outage_probe", role=UserRole.MANAGER, is_active=True)

    def broken_execute(*args, **kwargs):
        raise OperationalError("FATAL: terminating connection due to administrator command")

    from rest_framework.test import APIClient
    import apps.reporting.views as reporting_views

    api_client = APIClient()
    api_client.force_authenticate(user=fake_user)
    monkeypatch.setattr(reporting_views, "build_dashboard_summary", broken_execute)

    resp = api_client.get("/api/v1/reporting/dashboard/")
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "database_unavailable"
    assert body["error"]["trace_id"] == resp.headers["X-Trace-Id"]
    assert "FATAL" not in resp.content.decode("utf-8")
    assert "Traceback" not in resp.content.decode("utf-8")
