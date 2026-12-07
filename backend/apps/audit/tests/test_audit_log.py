"""Tests for append-only AuditLog immutability, before/after diffs, and DB trigger."""
from django.db import connection, DatabaseError
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditImmutabilityError, AuditLog
from apps.audit.services import record_audit_event

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.mark.django_db
def test_audit_log_redacts_secrets_and_blocks_orm_mutations():
    actor = User.objects.create_user(
        username="audit_admin",
        email="audit_admin@apex-erp.test",
        full_name="Audit Admin",
        password=STRONG_PASSWORD,
        role=UserRole.ADMIN,
    )
    entry = record_audit_event(
        action="accounts.role_changed",
        target_type="accounts.User",
        target_id=str(actor.id),
        actor=actor,
        before_values={"role": "sales", "password": "secret-should-redact"},
        after_values={"role": "manager", "token": "jwt-should-redact"},
    )
    assert entry.before_values["password"] == "[REDACTED]"
    assert entry.after_values["token"] == "[REDACTED]"

    # Instance update and delete must fail.
    entry.action = "tampered"
    with pytest.raises(AuditImmutabilityError):
        entry.save()

    with pytest.raises(AuditImmutabilityError):
        entry.delete()

    # Bulk queryset update and delete must fail.
    with pytest.raises(AuditImmutabilityError):
        AuditLog.objects.filter(id=entry.id).update(action="tampered")

    with pytest.raises(AuditImmutabilityError):
        AuditLog.objects.filter(id=entry.id).delete()


@pytest.mark.django_db
def test_role_change_records_before_and_after_values():
    admin = User.objects.create_user(
        username="admin_auditor",
        email="admin_aud@apex-erp.test",
        full_name="Admin Auditor",
        password=STRONG_PASSWORD,
        role=UserRole.ADMIN,
    )
    worker = User.objects.create_user(
        username="worker_one",
        email="worker@apex-erp.test",
        full_name="Worker One",
        password=STRONG_PASSWORD,
        role=UserRole.SALES,
    )

    client = APIClient()
    client.force_authenticate(user=admin)
    resp = client.patch(
        f"/api/v1/accounts/users/{worker.id}/",
        {"role": UserRole.PROCUREMENT},
        format="json",
    )
    assert resp.status_code == 200

    log = AuditLog.objects.filter(
        action="accounts.role_changed",
        target_id=str(worker.id),
    ).first()
    assert log is not None
    assert log.actor_id == admin.id
    assert log.before_values["role"] == UserRole.SALES
    assert log.after_values["role"] == UserRole.PROCUREMENT

    # Filter query params on /audit/logs/
    filtered = client.get(
        "/api/v1/audit/logs/",
        {
            "action": "accounts.role_changed",
            "target_type": "accounts.User",
            "actor_username": admin.username,
            "trace_id": log.trace_id,
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 1


@pytest.mark.postgres
@pytest.mark.django_db
def test_postgresql_trigger_blocks_raw_sql_audit_mutation():
    assert connection.vendor == "postgresql"
    entry = record_audit_event(
        action="security.trigger_check",
        target_type="audit.AuditLog",
    )
    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE audit_auditlog SET action = %s WHERE id = %s",
                ["tampered", str(entry.id)],
            )
    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM audit_auditlog WHERE id = %s",
                [str(entry.id)],
            )


@pytest.mark.postgres
@pytest.mark.django_db
def test_user_deactivation_does_not_conflict_with_postgres_audit_trigger():
    assert connection.vendor == "postgresql"
    admin = User.objects.create_user(
        username="pg_admin",
        email="pg_admin@apex-erp.test",
        full_name="PG Admin",
        password=STRONG_PASSWORD,
        role=UserRole.ADMIN,
    )
    target = User.objects.create_user(
        username="pg_sales",
        email="pg_sales@apex-erp.test",
        full_name="PG Sales",
        password=STRONG_PASSWORD,
        role=UserRole.SALES,
    )
    existing_log = record_audit_event(
        action="auth.login_success",
        target_type="accounts.User",
        target_id=str(target.id),
        actor=target,
    )

    client = APIClient()
    client.force_authenticate(user=admin)
    resp = client.patch(
        f"/api/v1/accounts/users/{target.id}/",
        {"is_active": False},
        format="json",
    )
    assert resp.status_code == 200
    target.refresh_from_db()
    assert target.is_active is False
    assert AuditLog.objects.filter(id=existing_log.id, actor_id=target.id).exists()
