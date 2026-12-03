"""Enforce append-only immutability on audit_auditlog via a PostgreSQL trigger."""
from django.db import migrations


def create_postgres_immutability_trigger(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_auditlog is append-only and cannot be modified or deleted';
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER audit_auditlog_immutable
        BEFORE UPDATE OR DELETE ON audit_auditlog
        FOR EACH ROW
        EXECUTE FUNCTION prevent_audit_log_mutation();
        """
    )


def drop_postgres_immutability_trigger(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        """
        DROP TRIGGER IF EXISTS audit_auditlog_immutable ON audit_auditlog;
        DROP FUNCTION IF EXISTS prevent_audit_log_mutation();
        """
    )


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            create_postgres_immutability_trigger,
            reverse_code=drop_postgres_immutability_trigger,
        ),
    ]
