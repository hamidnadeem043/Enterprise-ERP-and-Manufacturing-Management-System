"""Tests for the create_initial_admin management command."""
import os

from django.core.management import call_command
from django.core.management.base import CommandError
import pytest

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog


@pytest.mark.django_db
def test_create_initial_admin_fails_without_real_env_vars(monkeypatch):
    monkeypatch.delenv("ERP_INITIAL_ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("ERP_INITIAL_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ERP_INITIAL_ADMIN_PASSWORD", raising=False)
    with pytest.raises(CommandError):
        call_command("create_initial_admin")

    monkeypatch.setenv("ERP_INITIAL_ADMIN_USERNAME", "erp_admin")
    monkeypatch.setenv("ERP_INITIAL_ADMIN_EMAIL", "admin@apex-erp.test")
    monkeypatch.setenv("ERP_INITIAL_ADMIN_PASSWORD", "CHANGE_ME_BAD_PASSWORD")
    with pytest.raises(CommandError):
        call_command("create_initial_admin")


@pytest.mark.django_db
def test_create_initial_admin_creates_and_is_idempotent(monkeypatch):
    monkeypatch.setenv("ERP_INITIAL_ADMIN_USERNAME", "boot_admin")
    monkeypatch.setenv("ERP_INITIAL_ADMIN_EMAIL", "boot_admin@apex-erp.test")
    monkeypatch.setenv("ERP_INITIAL_ADMIN_FULL_NAME", "Boot Admin")
    monkeypatch.setenv("ERP_INITIAL_ADMIN_PASSWORD", "Timber!Admin#2026$Secure")

    call_command("create_initial_admin")
    admin = User.objects.get(username="boot_admin")
    assert admin.role == UserRole.ADMIN
    assert admin.is_superuser is True
    assert admin.password.startswith("argon2$")
    assert AuditLog.objects.filter(
        action="accounts.initial_admin_created",
        target_id=str(admin.id),
    ).exists()

    # Re-running is idempotent and does not raise.
    call_command("create_initial_admin")
    assert User.objects.filter(username="boot_admin").count() == 1
    assert os.environ["ERP_INITIAL_ADMIN_USERNAME"] == "boot_admin"
