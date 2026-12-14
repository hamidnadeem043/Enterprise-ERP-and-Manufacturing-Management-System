"""PostgreSQL 16 concurrency tests for sales orders: deadlocks, idempotency, and oversell."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading
import time
from unittest.mock import patch

from django.db import OperationalError, connection, connections
import pytest

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.inventory.models import ProductType, StockBalance
from apps.inventory.selectors import derive_stock_from_ledger
from apps.inventory.services import (
    InsufficientStockError,
    _lock_stock_balance,
    create_product,
    create_warehouse,
    record_stock_receipt,
)
from apps.sales.models import IdempotencyRecord, SalesOrder, SalesOrderLine
from apps.sales.services import create_customer, create_sales_order

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


def _seed_sales_concurrency_data(*, qty_a: Decimal, qty_b: Decimal):
    wh_user = User.objects.create_user(
        username="pg_sales_wh",
        email="pg_sales_wh@apex-erp.test",
        full_name="PG Sales WH",
        password=STRONG_PASSWORD,
        role=UserRole.WAREHOUSE,
    )
    sales_user = User.objects.create_user(
        username="pg_sales_rep",
        email="pg_sales_rep@apex-erp.test",
        full_name="PG Sales Rep",
        password=STRONG_PASSWORD,
        role=UserRole.SALES,
    )
    wh = create_warehouse(actor=wh_user, code="WH-SO-PG", name="PG Sales Warehouse")
    prod_a = create_product(
        actor=wh_user,
        sku="TEAK-ARMCHAIR",
        name="Teak Armchair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("90.0000"),
        unit_price=Decimal("220.00"),
    )
    prod_b = create_product(
        actor=wh_user,
        sku="TEAK-FOOTSTOOL",
        name="Teak Footstool",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("35.0000"),
        unit_price=Decimal("85.00"),
    )
    record_stock_receipt(actor=wh_user, product=prod_a, warehouse=wh, quantity=qty_a)
    record_stock_receipt(actor=wh_user, product=prod_b, warehouse=wh, quantity=qty_b)
    customer = create_customer(
        actor=sales_user,
        code="CUST-PG",
        name="Parallel Buyers Ltd",
    )
    return sales_user, wh, prod_a, prod_b, customer


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_opposite_order_multi_item_orders_never_deadlock():
    """Parallel orders listing [A, B] and [B, A] lock deterministically without deadlocks."""
    assert connection.vendor == "postgresql"
    sales_user, wh, prod_a, prod_b, customer = _seed_sales_concurrency_data(
        qty_a=Decimal("50.0000"),
        qty_b=Decimal("50.0000"),
    )
    connections.close_all()

    workers = 8
    barrier = threading.Barrier(workers)

    def place_order(idx: int) -> str:
        connections.close_all()
        try:
            items = (
                [
                    {"product_id": prod_a.id, "quantity": Decimal("2.0000")},
                    {"product_id": prod_b.id, "quantity": Decimal("3.0000")},
                ]
                if idx % 2 == 0
                else [
                    {"product_id": prod_b.id, "quantity": Decimal("3.0000")},
                    {"product_id": prod_a.id, "quantity": Decimal("2.0000")},
                ]
            )
            barrier.wait(timeout=10)
            http_status, _, created = create_sales_order(
                actor=sales_user,
                customer_id=customer.id,
                warehouse_id=wh.id,
                lines=items,
                idempotency_key=f"opposite-order-{idx}",
                auto_reserve=True,
            )
            assert http_status == 201 and created is True
            return "ok"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(place_order, range(workers)))

    assert results == ["ok"] * workers
    assert SalesOrder.objects.count() == workers
    assert StockBalance.objects.get(product=prod_a, warehouse=wh).quantity_reserved == Decimal("16")
    assert StockBalance.objects.get(product=prod_b, warehouse=wh).quantity_reserved == Decimal("24")


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_parallel_identical_idempotency_key_creates_single_order():
    """Two truly parallel requests with the same Idempotency-Key create exactly one order."""
    assert connection.vendor == "postgresql"
    sales_user, wh, prod_a, prod_b, customer = _seed_sales_concurrency_data(
        qty_a=Decimal("20.0000"),
        qty_b=Decimal("20.0000"),
    )
    connections.close_all()

    workers = 2
    barrier = threading.Barrier(workers)

    def submit_same_key(_idx: int) -> tuple[int, str, bool]:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            http_status, payload, created = create_sales_order(
                actor=sales_user,
                customer_id=customer.id,
                warehouse_id=wh.id,
                lines=[
                    {"product_id": prod_a.id, "quantity": Decimal("4.0000")},
                    {"product_id": prod_b.id, "quantity": Decimal("2.0000")},
                ],
                idempotency_key="parallel-idem-key-999",
                auto_reserve=True,
            )
            return http_status, payload["id"], created
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(submit_same_key, range(workers)))

    statuses = [r[0] for r in results]
    order_ids = {r[1] for r in results}
    created_flags = [r[2] for r in results]

    assert statuses == [201, 201]
    assert len(order_ids) == 1
    assert sorted(created_flags) == [False, True]
    assert SalesOrder.objects.count() == 1
    assert IdempotencyRecord.objects.count() == 1
    assert StockBalance.objects.get(product=prod_a, warehouse=wh).quantity_reserved == Decimal("4")
    assert StockBalance.objects.get(product=prod_b, warehouse=wh).quantity_reserved == Decimal("2")


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_parallel_orders_competing_for_limited_stock_are_all_or_nothing():
    """10 parallel multi-line orders compete for 10 units of A; max 3 succeed, 0 half-orders."""
    assert connection.vendor == "postgresql"
    sales_user, wh, prod_a, prod_b, customer = _seed_sales_concurrency_data(
        qty_a=Decimal("10.0000"),
        qty_b=Decimal("100.0000"),
    )
    connections.close_all()

    workers = 10
    barrier = threading.Barrier(workers)

    def attempt_order(idx: int) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            create_sales_order(
                actor=sales_user,
                customer_id=customer.id,
                warehouse_id=wh.id,
                # prod_b has plenty of stock, prod_a is scarce (3 each out of 10).
                lines=[
                    {"product_id": prod_b.id, "quantity": Decimal("5.0000")},
                    {"product_id": prod_a.id, "quantity": Decimal("3.0000")},
                ],
                idempotency_key=f"race-order-{idx}",
                auto_reserve=True,
            )
            return "created"
        except InsufficientStockError:
            return "insufficient"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(attempt_order, range(workers)))

    assert results.count("created") == 3
    assert results.count("insufficient") == 7

    # No half-created orders or orphaned lines/reservations for prod_b.
    assert SalesOrder.objects.count() == 3
    assert SalesOrderLine.objects.count() == 6
    assert IdempotencyRecord.objects.count() == 3

    bal_a = StockBalance.objects.get(product=prod_a, warehouse=wh)
    bal_b = StockBalance.objects.get(product=prod_b, warehouse=wh)
    assert bal_a.quantity_reserved == Decimal("9.0000")
    assert bal_a.quantity_available == Decimal("1.0000")
    assert bal_b.quantity_reserved == Decimal("15.0000")

    derived_a = derive_stock_from_ledger(
        company_code="DEFAULT", product_id=prod_a.id, warehouse_id=wh.id
    )
    derived_b = derive_stock_from_ledger(
        company_code="DEFAULT", product_id=prod_b.id, warehouse_id=wh.id
    )
    assert derived_a["quantity_reserved"] == Decimal("9.0000")
    assert derived_b["quantity_reserved"] == Decimal("15.0000")


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_opposite_order_multi_item_orders_deadlock_if_lock_ordering_removed():
    """Prove removing deterministic sorted lock ordering triggers a real PostgreSQL deadlock."""
    assert connection.vendor == "postgresql"
    sales_user, wh, prod_a, prod_b, customer = _seed_sales_concurrency_data(
        qty_a=Decimal("50.0000"),
        qty_b=Decimal("50.0000"),
    )
    connections.close_all()

    barrier = threading.Barrier(2)

    def unsorted_lock_in_request_order(*, company_code: str, items):
        # Intentionally lock in caller's unsorted request order and pause after first lock
        # so opposite-order transactions collide in an AB-BA lock cycle.
        locked = {}
        for idx, (product, warehouse) in enumerate(items):
            key = (str(product.id), str(warehouse.id))
            locked[key] = _lock_stock_balance(
                company_code=company_code,
                product=product,
                warehouse=warehouse,
            )
            if idx == 0:
                time.sleep(0.2)
        return locked

    def place_opposite_order(idx: int) -> str:
        connections.close_all()
        items = (
            [
                {"product_id": prod_a.id, "quantity": Decimal("1.0000")},
                {"product_id": prod_b.id, "quantity": Decimal("1.0000")},
            ]
            if idx == 0
            else [
                {"product_id": prod_b.id, "quantity": Decimal("1.0000")},
                {"product_id": prod_a.id, "quantity": Decimal("1.0000")},
            ]
        )
        try:
            barrier.wait(timeout=10)
            create_sales_order(
                actor=sales_user,
                customer_id=customer.id,
                warehouse_id=wh.id,
                lines=items,
                idempotency_key=f"unsorted-deadlock-{idx}",
                auto_reserve=True,
            )
            return "ok"
        except OperationalError as exc:
            return f"deadlock:{exc}"
        finally:
            connections.close_all()

    with patch(
        "apps.inventory.services._lock_stock_balances_for_items",
        side_effect=unsorted_lock_in_request_order,
    ):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(place_opposite_order, range(2)))

    assert any("deadlock" in r.lower() for r in results), f"Expected deadlock, got: {results}"
