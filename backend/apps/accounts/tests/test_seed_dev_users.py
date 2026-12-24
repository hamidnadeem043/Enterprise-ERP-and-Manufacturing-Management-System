"""Tests for the dev-only seed_dev_users management command."""
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
import pytest

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog

ROLE_PASS_ENVS = (
    "ERP_DEV_SALES_PASSWORD",
    "ERP_DEV_WAREHOUSE_PASSWORD",
    "ERP_DEV_PROCUREMENT_PASSWORD",
    "ERP_DEV_PRODUCTION_PASSWORD",
    "ERP_DEV_FINANCE_PASSWORD",
    "ERP_DEV_MANAGER_PASSWORD",
    "ERP_DEV_ADMIN_PASSWORD",
)


def _set_all_dev_passwords(monkeypatch):
    for idx, env_name in enumerate(ROLE_PASS_ENVS, start=1):
        monkeypatch.setenv(env_name, f"DevRole!Timber#2026_{idx}")


@pytest.mark.django_db
def test_seed_dev_users_refuses_when_debug_is_false(monkeypatch):
    _set_all_dev_passwords(monkeypatch)
    with override_settings(DEBUG=False):
        with pytest.raises(CommandError, match="DEBUG is False"):
            call_command("seed_dev_users")


@pytest.mark.django_db
def test_seed_dev_users_refuses_in_production_settings(monkeypatch):
    _set_all_dev_passwords(monkeypatch)
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.prod")
    with override_settings(DEBUG=True):
        with pytest.raises(CommandError, match="production settings"):
            call_command("seed_dev_users")

    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    with override_settings(DEBUG=True, SECURE_SSL_REDIRECT=True):
        with pytest.raises(CommandError, match="production settings"):
            call_command("seed_dev_users")


@pytest.mark.django_db
def test_seed_dev_users_requires_env_passwords_without_placeholders(monkeypatch):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    for env_name in ROLE_PASS_ENVS:
        monkeypatch.delenv(env_name, raising=False)

    with override_settings(DEBUG=True):
        with pytest.raises(CommandError, match="ERP_DEV_SALES_PASSWORD"):
            call_command("seed_dev_users")

        _set_all_dev_passwords(monkeypatch)
        monkeypatch.setenv("ERP_DEV_FINANCE_PASSWORD", "CHANGE_ME_DEV_FINANCE")
        with pytest.raises(CommandError, match="ERP_DEV_FINANCE_PASSWORD"):
            call_command("seed_dev_users")


@pytest.mark.django_db
def test_seed_dev_users_creates_all_seven_roles_idempotently(monkeypatch):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    _set_all_dev_passwords(monkeypatch)

    with override_settings(DEBUG=True, SECURE_SSL_REDIRECT=False):
        call_command("seed_dev_users")

        expected_usernames = {
            UserRole.SALES: "dev_sales",
            UserRole.WAREHOUSE: "dev_warehouse",
            UserRole.PROCUREMENT: "dev_procurement",
            UserRole.PRODUCTION: "dev_production",
            UserRole.FINANCE: "dev_finance",
            UserRole.MANAGER: "dev_manager",
            UserRole.ADMIN: "dev_admin",
        }
        for role, username in expected_usernames.items():
            user = User.objects.get(username=username)
            assert user.role == role
            assert user.password.startswith("argon2$")
            assert AuditLog.objects.filter(
                action="accounts.dev_user_seeded",
                target_id=str(user.id),
            ).exists()

        # Idempotent re-run must not duplicate or fail.
        call_command("seed_dev_users")
        assert User.objects.filter(username__in=list(expected_usernames.values())).count() == 7
