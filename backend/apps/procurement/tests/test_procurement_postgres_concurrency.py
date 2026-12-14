"""PostgreSQL 16 concurrency tests for procurement approvals and idempotent goods receipts."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading

from django.db import connection, connections
import pytest

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog
from apps.inventory.models import ProductType, StockBalance
from apps.inventory.services import create_product, create_warehouse
from apps.procurement.models import GoodsReceipt, PurchaseOrderStatus, PurchaseRequisitionStatus
from apps.procurement.services import (
    InvalidProcurementTransitionError,
    OverReceiptError,
    approve_requisition,
    create_purchase_order,
    create_purchase_requisition,
    create_supplier,
    issue_purchase_order,
    receive_purchase_order,
    submit_requisition,
)

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_concurrent_requisition_approvals_allow_exactly_one_approval():
    """Two managers approving the same submitted requisition concurrently yield 1 approval."""
    assert connection.vendor == "postgresql"
    requester = User.objects.create_user(
        username="pg_req_creator",
        email="pg_req@apex-erp.test",
        full_name="PG Requester",
        password=STRONG_PASSWORD,
        role=UserRole.PROCUREMENT,
    )
    mgr_a = User.objects.create_user(
        username="pg_mgr_a",
        email="pg_mgr_a@apex-erp.test",
        full_name="PG Manager A",
        password=STRONG_PASSWORD,
        role=UserRole.MANAGER,
    )
    mgr_b = User.objects.create_user(
        username="pg_mgr_b",
        email="pg_mgr_b@apex-erp.test",
        full_name="PG Manager B",
        password=STRONG_PASSWORD,
        role=UserRole.MANAGER,
    )
    wh = create_warehouse(actor=mgr_a, code="WH-PR-PG", name="PG Procurement Yard")
    oak = create_product(
        actor=mgr_a,
        sku="OAK-PG-PR",
        name="PG White Oak",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("25.0000"),
    )
    req = create_purchase_requisition(
        actor=requester,
        warehouse_id=wh.id,
        reason="Parallel approval race test",
        lines=[{"product_id": oak.id, "quantity": Decimal("10.0000")}],
    )
    submit_requisition(actor=requester, requisition=req)
    connections.close_all()

    barrier = threading.Barrier(2)

    def try_approve(manager_user: User) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            approve_requisition(actor=manager_user, requisition=req)
            return "approved"
        except InvalidProcurementTransitionError:
            return "conflict"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(try_approve, [mgr_a, mgr_b]))

    assert sorted(results) == ["approved", "conflict"]
    req.refresh_from_db()
    assert req.status == PurchaseRequisitionStatus.APPROVED
    assert req.reviewed_by_id in (mgr_a.id, mgr_b.id)
    assert (
        AuditLog.objects.filter(
            action="procurement.requisition_approved",
            target_id=str(req.id),
        ).count()
        == 1
    )


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_parallel_identical_goods_receipt_idempotency_credits_stock_once():
    """Two parallel identical receipt submissions with same Idempotency-Key credit stock once."""
    assert connection.vendor == "postgresql"
    proc_user = User.objects.create_user(
        username="pg_gr_proc",
        email="pg_gr_proc@apex-erp.test",
        full_name="PG Proc",
        password=STRONG_PASSWORD,
        role=UserRole.PROCUREMENT,
    )
    wh_user = User.objects.create_user(
        username="pg_gr_wh",
        email="pg_gr_wh@apex-erp.test",
        full_name="PG WH",
        password=STRONG_PASSWORD,
        role=UserRole.WAREHOUSE,
    )
    wh = create_warehouse(actor=wh_user, code="WH-GR-PG", name="PG Receiving Yard")
    oak = create_product(
        actor=wh_user,
        sku="OAK-PG-GR",
        name="PG Oak Plank",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("20.0000"),
    )
    sup = create_supplier(actor=proc_user, code="SUP-PG", name="PG Timber")
    po = create_purchase_order(
        actor=proc_user,
        supplier_id=sup.id,
        warehouse_id=wh.id,
        lines=[{"product_id": oak.id, "quantity_ordered": Decimal("10.0000")}],
    )
    issue_purchase_order(actor=wh_user, purchase_order=po)
    po_line = po.lines.first()
    connections.close_all()

    barrier = threading.Barrier(2)

    def submit_receipt(_idx: int) -> tuple[int, str, bool]:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            http_status, payload, created = receive_purchase_order(
                actor=wh_user,
                purchase_order=po,
                lines=[{"po_line_id": po_line.id, "quantity_received": Decimal("6.0000")}],
                idempotency_key="parallel-gr-key-1",
                receipt_number="GR-PG-001",
            )
            return http_status, payload["id"], created
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit_receipt, range(2)))

    assert [r[0] for r in results] == [201, 201]
    assert len({r[1] for r in results}) == 1
    assert sorted([r[2] for r in results]) == [False, True]
    assert GoodsReceipt.objects.count() == 1
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal("6.0000")
    po.refresh_from_db()
    assert po.status == PurchaseOrderStatus.PARTIALLY_RECEIVED


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_concurrent_over_receipt_race_allows_exactly_one_and_blocks_second():
    """Two receipts (6 and 6 vs 10 ordered) with distinct keys race; 1 succeeds, 1 over-receipts."""
    assert connection.vendor == "postgresql"
    proc_user = User.objects.create_user(
        username="pg_over_proc",
        email="pg_over_proc@apex-erp.test",
        full_name="PG Over Proc",
        password=STRONG_PASSWORD,
        role=UserRole.PROCUREMENT,
    )
    wh_user = User.objects.create_user(
        username="pg_over_wh",
        email="pg_over_wh@apex-erp.test",
        full_name="PG Over WH",
        password=STRONG_PASSWORD,
        role=UserRole.WAREHOUSE,
    )
    wh = create_warehouse(actor=wh_user, code="WH-OVER-PG", name="PG Over-Receipt Yard")
    oak = create_product(
        actor=wh_user,
        sku="OAK-OVER-PG",
        name="PG Oak Over",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("20.0000"),
    )
    sup = create_supplier(actor=proc_user, code="SUP-OVER-PG", name="PG Over Timber")
    po = create_purchase_order(
        actor=proc_user,
        supplier_id=sup.id,
        warehouse_id=wh.id,
        lines=[{"product_id": oak.id, "quantity_ordered": Decimal("10.0000")}],
    )
    issue_purchase_order(actor=wh_user, purchase_order=po)
    po_line = po.lines.first()
    connections.close_all()

    barrier = threading.Barrier(2)

    def attempt_receive(idx: int) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            receive_purchase_order(
                actor=wh_user,
                purchase_order=po,
                lines=[{"po_line_id": po_line.id, "quantity_received": Decimal("6.0000")}],
                idempotency_key=f"race-over-key-{idx}",
                receipt_number=f"GR-OVER-PG-{idx}",
            )
            return "received"
        except OverReceiptError:
            return "over_receipt"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt_receive, range(2)))

    assert sorted(results) == ["over_receipt", "received"]
    po_line.refresh_from_db()
    po.refresh_from_db()
    assert po_line.quantity_received == Decimal("6.0000")
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal("6.0000")
    assert po.status == PurchaseOrderStatus.PARTIALLY_RECEIVED
    assert GoodsReceipt.objects.count() == 1
