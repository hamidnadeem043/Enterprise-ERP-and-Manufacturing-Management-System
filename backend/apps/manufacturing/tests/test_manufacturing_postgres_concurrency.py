"""PostgreSQL 16 concurrency tests for work order reservations, locking, and production."""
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
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.manufacturing.models import ProductionRecord, WorkOrderStatus
from apps.manufacturing.services import (
    MaterialShortageError,
    create_bom,
    create_work_order,
    record_production,
    release_work_order,
)

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


def _seed_mfg_concurrency_data(*, oak_qty: Decimal):
    user = User.objects.create_user(
        username="pg_mfg_lead",
        email="pg_mfg_lead@apex-erp.test",
        full_name="PG Mfg Lead",
        password=STRONG_PASSWORD,
        role=UserRole.PRODUCTION,
    )
    wh_user = User.objects.create_user(
        username="pg_mfg_wh",
        email="pg_mfg_wh@apex-erp.test",
        full_name="PG Mfg WH",
        password=STRONG_PASSWORD,
        role=UserRole.WAREHOUSE,
    )
    wh = create_warehouse(actor=wh_user, code="WH-MFG-PG", name="PG Assembly Floor")
    oak = create_product(
        actor=wh_user,
        sku="OAK-MFG-PG",
        name="PG Oak Plank",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("20.0000"),
    )
    chair = create_product(
        actor=wh_user,
        sku="CHAIR-MFG-PG",
        name="PG Oak Chair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("40.0000"),
        unit_price=Decimal("150.00"),
    )
    record_stock_receipt(actor=wh_user, product=oak, warehouse=wh, quantity=oak_qty)
    create_bom(
        actor=user,
        product_id=chair.id,
        lines=[{"component_id": oak.id, "quantity_per_unit": Decimal("2.0000")}],
    )
    return user, wh, oak, chair


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_competing_work_order_releases_never_over_reserve_components():
    """Two WOs each needing 6 oak compete for 10 oak: 1 releases, 1 gets MaterialShortageError."""
    assert connection.vendor == "postgresql"
    user, wh, oak, chair = _seed_mfg_concurrency_data(oak_qty=Decimal("10.0000"))
    wo1 = create_work_order(
        actor=user, product_id=chair.id, warehouse_id=wh.id, quantity_planned=Decimal("3.0000")
    )
    wo2 = create_work_order(
        actor=user, product_id=chair.id, warehouse_id=wh.id, quantity_planned=Decimal("3.0000")
    )
    connections.close_all()

    barrier = threading.Barrier(2)

    def try_release(wo) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            release_work_order(actor=user, work_order=wo)
            return "released"
        except MaterialShortageError:
            return "shortage"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(try_release, [wo1, wo2]))

    assert sorted(results) == ["released", "shortage"]
    bal = StockBalance.objects.get(product=oak, warehouse=wh)
    assert bal.quantity_reserved == Decimal("6.0000")
    assert bal.quantity_available == Decimal("4.0000")

    derived = derive_stock_from_ledger(
        company_code="DEFAULT", product_id=oak.id, warehouse_id=wh.id
    )
    assert derived["quantity_reserved"] == Decimal("6.0000")


def _run_contending_releases_with_read_barrier(*, use_for_update: bool):
    user, wh, oak, chair = _seed_mfg_concurrency_data(oak_qty=Decimal("10.0000"))
    wos = [
        create_work_order(
            actor=user,
            product_id=chair.id,
            warehouse_id=wh.id,
            quantity_planned=Decimal("3.0000"),
        )
        for _ in range(6)
    ]
    connections.close_all()

    barrier = threading.Barrier(len(wos))
    read_barrier = threading.Barrier(len(wos))

    def instrumented_balance(*, company_code: str, product, warehouse) -> StockBalance:
        qs = StockBalance.objects.select_for_update() if use_for_update else StockBalance.objects
        bal = qs.get(
            company_code=company_code,
            product=product,
            warehouse=warehouse,
        )
        try:
            read_barrier.wait(timeout=1)
        except threading.BrokenBarrierError:
            pass
        return bal

    def try_release(wo) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            release_work_order(actor=user, work_order=wo)
            return "released"
        except MaterialShortageError:
            return "shortage"
        except DatabaseError:
            return "db_error"
        finally:
            connections.close_all()

    with patch("apps.inventory.services._lock_stock_balance", side_effect=instrumented_balance):
        with ThreadPoolExecutor(max_workers=len(wos)) as pool:
            results = list(pool.map(try_release, wos))

    bal = StockBalance.objects.get(product=oak, warehouse=wh)
    derived = derive_stock_from_ledger(
        company_code="DEFAULT", product_id=oak.id, warehouse_id=wh.id
    )
    return results, bal, derived


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_competing_work_order_releases_hold_with_read_barrier_when_locked():
    """With FOR UPDATE active, the same read barrier still serializes safely (no oversell)."""
    assert connection.vendor == "postgresql"
    results, bal, derived = _run_contending_releases_with_read_barrier(use_for_update=True)
    assert results.count("released") == 1
    assert results.count("shortage") == 5
    assert bal.quantity_reserved == Decimal("6.0000")
    assert derived["quantity_reserved"] == Decimal("6.0000")


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_competing_work_order_releases_fail_without_locking():
    """Removing row locks under the exact same barrier allows over-reservation/corruption."""
    assert connection.vendor == "postgresql"
    results, bal, derived = _run_contending_releases_with_read_barrier(use_for_update=False)
    oversold = results.count("released") > 1
    corrupted = derived["quantity_reserved"] != bal.quantity_reserved
    assert oversold or corrupted or derived["quantity_reserved"] > Decimal("10.0000")


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_parallel_identical_production_records_credit_stock_once():
    """Two parallel production requests with the same Idempotency-Key credit stock once."""
    assert connection.vendor == "postgresql"
    user, wh, oak, chair = _seed_mfg_concurrency_data(oak_qty=Decimal("10.0000"))
    wo = create_work_order(
        actor=user, product_id=chair.id, warehouse_id=wh.id, quantity_planned=Decimal("4.0000")
    )
    release_work_order(actor=user, work_order=wo)
    connections.close_all()

    barrier = threading.Barrier(2)

    def produce_same_key(_idx: int) -> tuple[int, str, bool]:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            http_status, payload, created = record_production(
                actor=user,
                work_order=wo,
                quantity_produced=Decimal("2.0000"),
                idempotency_key="parallel-mfg-prod-1",
                notes="Shift A",
            )
            return http_status, payload["id"], created
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(produce_same_key, range(2)))

    assert [r[0] for r in results] == [201, 201]
    assert len({r[1] for r in results}) == 1
    assert sorted([r[2] for r in results]) == [False, True]
    assert ProductionRecord.objects.count() == 1

    wo.refresh_from_db()
    assert wo.status == WorkOrderStatus.IN_PROGRESS
    assert wo.quantity_produced == Decimal("2.0000")
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_on_hand == Decimal("2")
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal("6")
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal("4")
