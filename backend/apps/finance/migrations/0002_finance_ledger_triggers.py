"""Add PostgreSQL deferred balance constraint triggers and posted immutability triggers."""
from django.db import migrations


def create_finance_ledger_triggers(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        """
        CREATE OR REPLACE FUNCTION check_posted_journalentry_balance()
        RETURNS trigger AS $$
        DECLARE
            line_count integer;
            total_debit numeric(14, 2);
            total_credit numeric(14, 2);
        BEGIN
            IF NEW.status = 'posted' THEN
                SELECT COUNT(*), COALESCE(SUM(debit), 0), COALESCE(SUM(credit), 0)
                INTO line_count, total_debit, total_credit
                FROM finance_journalline
                WHERE entry_id = NEW.id;

                IF line_count < 2 OR total_debit <= 0 OR total_debit <> total_credit THEN
                    RAISE EXCEPTION 'Posted journal entry is unbalanced or incomplete';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE CONSTRAINT TRIGGER finance_journalentry_balanced
        AFTER INSERT OR UPDATE ON finance_journalentry
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION check_posted_journalentry_balance();

        CREATE OR REPLACE FUNCTION check_posted_journalline_balance()
        RETURNS trigger AS $$
        DECLARE
            target_entry_id uuid;
            entry_status varchar(16);
            line_count integer;
            total_debit numeric(14, 2);
            total_credit numeric(14, 2);
        BEGIN
            target_entry_id := COALESCE(NEW.entry_id, OLD.entry_id);
            SELECT status INTO entry_status
            FROM finance_journalentry
            WHERE id = target_entry_id;

            IF entry_status = 'posted' THEN
                SELECT COUNT(*), COALESCE(SUM(debit), 0), COALESCE(SUM(credit), 0)
                INTO line_count, total_debit, total_credit
                FROM finance_journalline
                WHERE entry_id = target_entry_id;

                IF line_count < 2 OR total_debit <= 0 OR total_debit <> total_credit THEN
                    RAISE EXCEPTION 'Posted journal entry is unbalanced or incomplete';
                END IF;
            END IF;
            RETURN COALESCE(NEW, OLD);
        END;
        $$ LANGUAGE plpgsql;

        CREATE CONSTRAINT TRIGGER finance_journalline_balanced
        AFTER INSERT OR UPDATE OR DELETE ON finance_journalline
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION check_posted_journalline_balance();

        CREATE OR REPLACE FUNCTION prevent_posted_journalentry_mutation()
        RETURNS trigger AS $$
        BEGIN
            IF OLD.status = 'posted' THEN
                RAISE EXCEPTION
                    'Posted journal entries in finance_journalentry are immutable and cannot be modified or deleted';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER finance_journalentry_immutable
        BEFORE UPDATE OR DELETE ON finance_journalentry
        FOR EACH ROW
        EXECUTE FUNCTION prevent_posted_journalentry_mutation();

        CREATE OR REPLACE FUNCTION prevent_posted_journalline_mutation()
        RETURNS trigger AS $$
        DECLARE
            entry_status varchar(16);
        BEGIN
            SELECT status INTO entry_status
            FROM finance_journalentry
            WHERE id = OLD.entry_id;

            IF entry_status = 'posted' THEN
                RAISE EXCEPTION
                    'Posted journal lines in finance_journalline are immutable and cannot be modified or deleted';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        CREATE TRIGGER finance_journalline_immutable
        BEFORE UPDATE OR DELETE ON finance_journalline
        FOR EACH ROW
        EXECUTE FUNCTION prevent_posted_journalline_mutation();
        """
    )


def drop_finance_ledger_triggers(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        """
        DROP TRIGGER IF EXISTS finance_journalline_immutable ON finance_journalline;
        DROP FUNCTION IF EXISTS prevent_posted_journalline_mutation();
        DROP TRIGGER IF EXISTS finance_journalentry_immutable ON finance_journalentry;
        DROP FUNCTION IF EXISTS prevent_posted_journalentry_mutation();
        DROP TRIGGER IF EXISTS finance_journalline_balanced ON finance_journalline;
        DROP FUNCTION IF EXISTS check_posted_journalline_balance();
        DROP TRIGGER IF EXISTS finance_journalentry_balanced ON finance_journalentry;
        DROP FUNCTION IF EXISTS check_posted_journalentry_balance();
        """
    )


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            create_finance_ledger_triggers,
            reverse_code=drop_finance_ledger_triggers,
        ),
    ]
