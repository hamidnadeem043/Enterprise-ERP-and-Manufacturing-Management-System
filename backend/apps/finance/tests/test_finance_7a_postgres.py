"""PostgreSQL 16 trigger, CHECK constraint, and posting idempotency tests for Phase 7a."""
import calendar
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
import threading
import uuid

from django.db import DatabaseError, connection, connections, transaction
from django.utils import timezone
import pytest

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.finance.models import AccountCode, JournalEntry, JournalEntryStatus
from apps.finance.services import (
    create_accounting_period,
    ensure_default_chart_of_accounts,
    post_automatic_journal_entry,
)

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


def _seed_pg_finance():
    user = User.objects.create_user(
        username="pg_fin_user",
        email="pg_fin@apex-erp.test",
        full_name="PG Finance",
        password=STRONG_PASSWORD,
        role=UserRole.FINANCE,
    )
    accounts = ensure_default_chart_of_accounts(company_code="DEFAULT")
    today = timezone.localdate()
    last_day = calendar.monthrange(today.year, today.month)[1]
    period = create_accounting_period(
        actor=user,
        name=f"{today.year:04d}-{today.month:02d}",
        start_date=date(today.year, today.month, 1),
        end_date=date(today.year, today.month, last_day),
    )
    return user, accounts, period, today


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_raw_sql_unbalanced_journal_entry_fails_at_commit():
    """PostgreSQL DEFERRABLE INITIALLY DEFERRED trigger allows inserts, rejects at COMMIT."""
    assert connection.vendor == "postgresql"
    user, accounts, period, today = _seed_pg_finance()
    cash_id = str(accounts[AccountCode.CASH].id)
    rev_id = str(accounts[AccountCode.REVENUE].id)
    entry_id = str(uuid.uuid4())

    transaction.set_autocommit(False)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO finance_journalentry (
                    id, company_code, entry_number, entry_date, period_id, status,
                    is_manual, source_type, source_id, event, description, currency,
                    created_by_id, posted_by_id, posted_at, created_at
                ) VALUES (
                    %s, 'DEFAULT', 'JE-RAW-UNBAL', %s, %s, 'posted',
                    false, '', '', '', 'Raw SQL unbalanced test', 'USD',
                    %s, %s, NOW(), NOW()
                )
                """,
                [entry_id, today, str(period.id), str(user.id), str(user.id)],
            )
            cursor.execute(
                """
                INSERT INTO finance_journalline (
                    id, entry_id, line_number, account_id, debit, credit, description
                ) VALUES (%s, %s, 1, %s, 100.00, 0.00, 'DR cash')
                """,
                [str(uuid.uuid4()), entry_id, cash_id],
            )
            cursor.execute(
                """
                INSERT INTO finance_journalline (
                    id, entry_id, line_number, account_id, debit, credit, description
                ) VALUES (%s, %s, 2, %s, 0.00, 99.00, 'CR revenue short by 1')
                """,
                [str(uuid.uuid4()), entry_id, rev_id],
            )

        with pytest.raises(DatabaseError):
            transaction.commit()
    finally:
        transaction.rollback()
        transaction.set_autocommit(True)

    assert not JournalEntry.objects.filter(id=entry_id).exists()


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_raw_sql_update_and_delete_of_posted_lines_and_entries_blocked():
    """PostgreSQL triggers block UPDATE and DELETE on posted JournalLine and JournalEntry rows."""
    assert connection.vendor == "postgresql"
    user, accounts, _, _ = _seed_pg_finance()
    entry, _ = post_automatic_journal_entry(
        actor=user,
        source_type="test.Postgres",
        source_id="imm-1",
        event="posted",
        description="Immutability check",
        lines=[
            {"account": accounts[AccountCode.CASH], "debit": Decimal("50.00")},
            {"account": accounts[AccountCode.REVENUE], "credit": Decimal("50.00")},
        ],
    )
    assert entry.status == JournalEntryStatus.POSTED
    line = entry.lines.first()

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE finance_journalline SET debit = 999.00 WHERE id = %s",
                [str(line.id)],
            )

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM finance_journalline WHERE id = %s",
                [str(line.id)],
            )

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE finance_journalentry SET description = 'tampered' WHERE id = %s",
                [str(entry.id)],
            )

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM finance_journalentry WHERE id = %s",
                [str(entry.id)],
            )


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_raw_sql_journal_line_check_constraints_reject_invalid_debit_credit():
    """CHECK constraints reject negative or dual debit/credit values on JournalLine."""
    assert connection.vendor == "postgresql"
    user, accounts, period, today = _seed_pg_finance()
    entry_id = str(uuid.uuid4())
    cash_id = str(accounts[AccountCode.CASH].id)

    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO finance_journalentry (
                id, company_code, entry_number, entry_date, period_id, status,
                is_manual, source_type, source_id, event, description, currency,
                created_by_id, created_at
            ) VALUES (
                %s, 'DEFAULT', 'JE-RAW-CHK', %s, %s, 'draft',
                false, '', '', '', 'Draft check test', 'USD', %s, NOW()
            )
            """,
            [entry_id, today, str(period.id), str(user.id)],
        )

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO finance_journalline (
                    id, entry_id, line_number, account_id, debit, credit, description
                ) VALUES (%s, %s, 1, %s, 10.00, 10.00, 'Both non-zero')
                """,
                [str(uuid.uuid4()), entry_id, cash_id],
            )

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO finance_journalline (
                    id, entry_id, line_number, account_id, debit, credit, description
                ) VALUES (%s, %s, 2, %s, -5.00, 0.00, 'Negative debit')
                """,
                [str(uuid.uuid4()), entry_id, cash_id],
            )


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_parallel_automatic_postings_are_idempotent_on_postgres():
    """Two parallel threads posting the same (source_type, source_id, event) create one entry."""
    assert connection.vendor == "postgresql"
    user, accounts, _, _ = _seed_pg_finance()
    connections.close_all()

    barrier = threading.Barrier(2)

    def attempt_post(_idx: int):
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            entry, created = post_automatic_journal_entry(
                actor=user,
                source_type="procurement.GoodsReceipt",
                source_id="pg-race-gr-1",
                event="goods_receipt",
                description="Parallel receipt race",
                lines=[
                    {
                        "account": accounts[AccountCode.RAW_MATERIAL_INVENTORY],
                        "debit": Decimal("100.00"),
                    },
                    {"account": accounts[AccountCode.GRNI], "credit": Decimal("100.00")},
                ],
            )
            return str(entry.id), created
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt_post, range(2)))

    assert len({r[0] for r in results}) == 1
    assert sorted([r[1] for r in results]) == [False, True]
    assert JournalEntry.objects.filter(
        source_type="procurement.GoodsReceipt",
        source_id="pg-race-gr-1",
        event="goods_receipt",
    ).count() == 1
