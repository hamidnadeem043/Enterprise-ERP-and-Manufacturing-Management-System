"""Enforce append-only immutability on inventory_inventorytransaction via PostgreSQL trigger."""
from django.db import migrations


def create_ledger_immutability_trigger(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_inventory_ledger_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION
                'inventory_inventorytransaction is append-only and cannot be modified or deleted';
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER inventory_ledger_immutable
        BEFORE UPDATE OR DELETE ON inventory_inventorytransaction
        FOR EACH ROW
        EXECUTE FUNCTION prevent_inventory_ledger_mutation();
        """
    )


def drop_ledger_immutability_trigger(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        """
        DROP TRIGGER IF EXISTS inventory_ledger_immutable ON inventory_inventorytransaction;
        DROP FUNCTION IF EXISTS prevent_inventory_ledger_mutation();
        """
    )


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            create_ledger_immutability_trigger,
            reverse_code=drop_ledger_immutability_trigger,
        ),
    ]
