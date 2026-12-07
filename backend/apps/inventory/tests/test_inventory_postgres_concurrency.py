"""PostgreSQL 16 concurrency, row-locking, and ledger-trigger tests.

Uses real separate database connections across parallel threads with
transaction=True (transactional tests disabled) to verify SELECT ... FOR UPDATE.
"""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading
from unittest.mock import patch

from django.db import DatabaseError, connection, connections
import pytest

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.inventory.models import ProductType, StockBalance
from apps.inventory.selectors import derive_stock_from_ledger
from apps.inventory.services import (
    InsufficientStockError,
    create_product,
    create_warehouse,
    record_stock_receipt,
    reserve_stock,
)

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


def _seed_stock(quantity: Decimal) -> tuple[User, object, object]:
    user = User.objects.create_user(
        username="pg_conc_wh",
        email="pg_conc_wh@apex-erp.test",
        full_name="Concurrency Warehouse",
        password=STRONG_PASSWORD,
        role=UserRole.WAREHOUSE,
    )
    wh = create_warehouse(actor=user, code="WH-PG", name="PG Concurrency Yard")
    prod = create_product(
        actor=user,
        sku="WALNUT-TABLE-TOP",
        name="Walnut Dining Table Top",
        product_type=ProductType.COMPONENT,
        unit_cost=Decimal("120.0000"),
        unit_price=Decimal("250.00"),
    )
    record_stock_receipt(actor=user, product=prod, warehouse=wh, quantity=quantity)
    return user, wh, prod


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_postgresql_ledger_trigger_blocks_raw_sql_mutation():
    assert connection.vendor == "postgresql"
    user, wh, prod = _seed_stock(Decimal("5.0000"))
    tx = prod.ledger_transactions.first()
    assert tx is not None

    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE inventory_inventorytransaction SET quantity_delta = 999 WHERE id = %s",
                [str(tx.id)],
            )
    with pytest.raises(DatabaseError):
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM inventory_inventorytransaction WHERE id = %s",
                [str(tx.id)],
            )


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_concurrent_reservations_never_oversell_or_go_negative():
    """12 parallel DB connections compete for 10 units (3 each); exactly 3 must succeed."""
    assert connection.vendor == "postgresql"
    user, wh, prod = _seed_stock(Decimal("10.0000"))
    connections.close_all()

    workers = 12
    barrier = threading.Barrier(workers)

    def attempt_reserve(idx: int) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            reserve_stock(
                actor=user,
                product=prod,
                warehouse=wh,
                quantity=Decimal("3.0000"),
                reference_type="sales.Order",
                reference_id=f"SO-{idx}",
            )
            return "reserved"
        except InsufficientStockError:
            return "insufficient"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(attempt_reserve, range(workers)))

    assert results.count("reserved") == 3
    assert results.count("insufficient") == 9

    balance = StockBalance.objects.get(product=prod, warehouse=wh)
    assert balance.quantity_on_hand == Decimal("10.0000")
    assert balance.quantity_reserved == Decimal("9.0000")
    assert balance.quantity_available == Decimal("1.0000")

    derived = derive_stock_from_ledger(
        company_code="DEFAULT",
        product_id=prod.id,
        warehouse_id=wh.id,
    )
    assert derived["quantity_on_hand"] == balance.quantity_on_hand
    assert derived["quantity_reserved"] == balance.quantity_reserved
    assert derived["quantity_available"] == balance.quantity_available


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_concurrency_fails_if_select_for_update_locking_removed():
    """Prove that removing select_for_update() breaks reservation safety under contention."""
    assert connection.vendor == "postgresql"
    user, wh, prod = _seed_stock(Decimal("10.0000"))
    connections.close_all()

    workers = 10
    barrier = threading.Barrier(workers)

    def unlocked_balance(*, company_code: str, product, warehouse) -> StockBalance:
        return StockBalance.objects.get(
            company_code=company_code,
            product=product,
            warehouse=warehouse,
        )

    def attempt_unlocked_reserve(idx: int) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            reserve_stock(
                actor=user,
                product=prod,
                warehouse=wh,
                quantity=Decimal("3.0000"),
                reference_type="sales.Order",
                reference_id=f"UNLOCKED-{idx}",
            )
            return "reserved"
        except InsufficientStockError:
            return "insufficient"
        except DatabaseError:
            return "db_error"
        finally:
            connections.close_all()

    with patch("apps.inventory.services._lock_stock_balance", side_effect=unlocked_balance):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(attempt_unlocked_reserve, range(workers)))

    balance = StockBalance.objects.get(product=prod, warehouse=wh)
    derived = derive_stock_from_ledger(
        company_code="DEFAULT",
        product_id=prod.id,
        warehouse_id=wh.id,
    )

    # Without FOR UPDATE locking, parallel READ COMMITTED transactions oversell (> 3 successes)
    # and/or corrupt StockBalance vs ledger consistency.
    oversold = results.count("reserved") > 3
    ledger_corrupted = derived["quantity_reserved"] != balance.quantity_reserved
    assert oversold or ledger_corrupted or derived["quantity_reserved"] > Decimal("10.0000")
