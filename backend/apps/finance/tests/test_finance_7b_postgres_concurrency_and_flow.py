"""PostgreSQL 16 concurrency, negative-lock, SoD constraint, and whole-flow invariant tests."""
import calendar
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
import threading
from unittest.mock import patch

from django.core.management import call_command
from django.db import DatabaseError, connection, connections
from django.test import override_settings
from django.utils import timezone
import pytest

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.finance.models import (
    AccountCode,
    CustomerPayment,
    Invoice,
    InvoiceStatus,
    JournalEntry,
    JournalEntryStatus,
)
from apps.finance.selectors import (
    get_account_ledger,
    get_ar_aging,
    get_inventory_valuation_report,
    get_trial_balance,
)
from apps.finance.services import (
    DuplicateInvoiceError,
    OverPaymentError,
    create_accounting_period,
    create_invoice_from_sales_order,
    create_manual_journal,
    ensure_default_chart_of_accounts,
    record_customer_payment,
    submit_manual_journal,
)
from apps.inventory.models import ProductType, StockBalance
from apps.inventory.selectors import list_products, list_warehouses
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.manufacturing.selectors import list_boms
from apps.manufacturing.services import (
    create_work_order,
    record_production,
    release_work_order,
)
from apps.procurement.selectors import list_suppliers
from apps.procurement.services import (
    approve_requisition,
    convert_requisition_to_po,
    create_purchase_order,
    create_purchase_requisition,
    issue_purchase_order,
    receive_purchase_order,
    submit_requisition,
)
from apps.sales.models import SalesOrder
from apps.sales.selectors import list_customers
from apps.sales.services import create_customer, create_sales_order, dispatch_sales_order

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


def _seed_pg_invoice_and_payment_base():
    fin_user = User.objects.create_user(
        username="pg_fin7b",
        email="pg_fin7b@apex-erp.test",
        full_name="PG Finance 7B",
        password=STRONG_PASSWORD,
        role=UserRole.FINANCE,
    )
    wh_user = User.objects.create_user(
        username="pg_wh7b",
        email="pg_wh7b@apex-erp.test",
        full_name="PG WH 7B",
        password=STRONG_PASSWORD,
        role=UserRole.WAREHOUSE,
    )
    sales_user = User.objects.create_user(
        username="pg_sales7b",
        email="pg_sales7b@apex-erp.test",
        full_name="PG Sales 7B",
        password=STRONG_PASSWORD,
        role=UserRole.SALES,
    )
    ensure_default_chart_of_accounts(company_code="DEFAULT")
    today = timezone.localdate()
    last_day = calendar.monthrange(today.year, today.month)[1]
    create_accounting_period(
        actor=fin_user,
        name=f"{today.year:04d}-{today.month:02d}",
        start_date=date(today.year, today.month, 1),
        end_date=date(today.year, today.month, last_day),
    )
    wh = create_warehouse(actor=wh_user, code="WH-PG7B", name="PG Dispatch WH")
    chair = create_product(
        actor=wh_user,
        sku="CHAIR-PG7B",
        name="PG Chair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("70.0000"),
        unit_price=Decimal("200.00"),
    )
    record_stock_receipt(
        actor=wh_user, product=chair, warehouse=wh, quantity=Decimal("10.0000"),
        unit_cost=Decimal("70.0000"),
    )
    customer = create_customer(actor=sales_user, code="CUST-PG7B", name="PG Customer")
    _, so_payload, _ = create_sales_order(
        actor=sales_user,
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "1.0000"}],
        idempotency_key="pg-7b-so-1",
    )
    order = SalesOrder.objects.get(id=so_payload["id"])
    dispatch_sales_order(actor=wh_user, order=order)
    return fin_user, order


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_manual_journal_sod_db_check_constraint_blocks_self_post():
    """PostgreSQL CHECK constraint rejects manual journals where created_by == posted_by."""
    assert connection.vendor == "postgresql"
    fin_user = User.objects.create_user(
        username="pg_sod_fin",
        email="pg_sod_fin@apex-erp.test",
        full_name="PG SoD Fin",
        password=STRONG_PASSWORD,
        role=UserRole.FINANCE,
    )
    ensure_default_chart_of_accounts(company_code="DEFAULT")
    today = timezone.localdate()
    last_day = calendar.monthrange(today.year, today.month)[1]
    create_accounting_period(
        actor=fin_user,
        name=f"{today.year:04d}-{today.month:02d}",
        start_date=date(today.year, today.month, 1),
        end_date=date(today.year, today.month, last_day),
    )
    entry = create_manual_journal(
        actor=fin_user,
        description="DB check constraint SoD test",
        lines=[
            {"account_code": AccountCode.COGS, "debit": Decimal("15.00")},
            {"account_code": AccountCode.CASH, "credit": Decimal("15.00")},
        ],
    )
    submit_manual_journal(actor=fin_user, entry=entry)

    # Bypassing the service layer must still fail on PostgreSQL finance_manual_journal_sod.
    with pytest.raises(DatabaseError):
        JournalEntry.objects.filter(pk=entry.pk).update(
            status=JournalEntryStatus.POSTED,
            posted_by=fin_user,
            posted_at=timezone.now(),
        )


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_parallel_invoice_creation_for_same_order_creates_exactly_one_invoice():
    """Parallel invoice creation (distinct keys) yields exactly 1 invoice on PostgreSQL."""
    assert connection.vendor == "postgresql"
    fin_user, order = _seed_pg_invoice_and_payment_base()
    connections.close_all()

    workers = 4
    barrier = threading.Barrier(workers)

    def try_invoice(idx: int) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            http_status, _, _ = create_invoice_from_sales_order(
                actor=fin_user,
                sales_order_id=order.id,
                idempotency_key=f"race-inv-key-{idx}",
            )
            return f"status-{http_status}"
        except DuplicateInvoiceError:
            return "duplicate"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(try_invoice, range(workers)))

    assert results.count("status-201") == 1
    assert results.count("duplicate") == workers - 1
    assert Invoice.objects.filter(sales_order=order).count() == 1


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_parallel_customer_payments_never_overpay_and_fail_when_lock_removed():
    """Concurrent payments serialize with FOR UPDATE; removing lock breaks overpayment safety."""
    assert connection.vendor == "postgresql"
    fin_user, order = _seed_pg_invoice_and_payment_base()
    _, inv_payload, _ = create_invoice_from_sales_order(
        actor=fin_user,
        sales_order_id=order.id,
        idempotency_key="pg-pay-inv-1",
    )
    invoice = Invoice.objects.get(id=inv_payload["id"])
    connections.close_all()

    workers = 4
    barrier = threading.Barrier(workers)

    def try_pay(idx: int) -> str:
        connections.close_all()
        try:
            barrier.wait(timeout=10)
            record_customer_payment(
                actor=fin_user,
                invoice=invoice,
                amount=Decimal("120.00"),
                idempotency_key=f"race-pay-{idx}",
            )
            return "paid"
        except OverPaymentError:
            return "overpay"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(try_pay, range(workers)))

    assert results.count("paid") == 1
    assert results.count("overpay") == workers - 1
    invoice.refresh_from_db()
    assert invoice.amount_paid == Decimal("120.00")
    assert invoice.balance_due == Decimal("80.00")
    assert CustomerPayment.objects.filter(invoice=invoice).count() == 1

    # Negative concurrency proof: remove FOR UPDATE lock on invoice with a read barrier.
    # Second order + invoice ($200.00).
    sales_user = User.objects.get(username="pg_sales7b")
    wh_user = User.objects.get(username="pg_wh7b")
    wh = list_warehouses(company_code="DEFAULT").get(code="WH-PG7B")
    chair = list_products(company_code="DEFAULT").get(sku="CHAIR-PG7B")
    cust = list_customers(company_code="DEFAULT").get(code="CUST-PG7B")
    _, so2_payload, _ = create_sales_order(
        actor=sales_user,
        customer_id=cust.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "1.0000"}],
        idempotency_key="pg-7b-so-neg",
    )
    so2 = SalesOrder.objects.get(id=so2_payload["id"])
    dispatch_sales_order(actor=wh_user, order=so2)
    _, inv2_payload, _ = create_invoice_from_sales_order(
        actor=fin_user, sales_order_id=so2.id, idempotency_key="pg-pay-inv-neg"
    )
    inv2 = Invoice.objects.get(id=inv2_payload["id"])
    connections.close_all()

    start_barrier = threading.Barrier(workers)
    read_barrier = threading.Barrier(workers)

    def unlocked_invoice(invoice_id) -> Invoice:
        inv = Invoice.objects.get(pk=invoice_id)
        try:
            read_barrier.wait(timeout=1)
        except threading.BrokenBarrierError:
            pass
        return inv

    def try_unlocked_pay(idx: int) -> str:
        connections.close_all()
        try:
            start_barrier.wait(timeout=10)
            record_customer_payment(
                actor=fin_user,
                invoice=inv2,
                amount=Decimal("120.00"),
                idempotency_key=f"unlocked-pay-{idx}",
            )
            return "paid"
        except OverPaymentError:
            return "overpay"
        except DatabaseError:
            return "db_error"
        finally:
            connections.close_all()

    with patch("apps.finance.services._lock_invoice_for_payment", side_effect=unlocked_invoice):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            neg_results = list(pool.map(try_unlocked_pay, range(workers)))

    # Without FOR UPDATE locking, parallel $120 payments against $200 crash into DB constraint
    # error or overwrite each other cleanly instead of clean serialized OverPaymentError.
    assert neg_results.count("db_error") >= 1 or neg_results.count("paid") > 1


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
@override_settings(ERP_DEFAULT_TAX_RATE=Decimal("0.10"))
def test_whole_order_to_cash_invariant_from_fresh_seeded_database():
    """Fresh DB -> seed_demo_data -> PO -> GR -> WO -> Produce -> Dispatch -> Invoice -> Pay."""
    assert connection.vendor == "postgresql"

    admin = User.objects.create_superuser(
        username="flow_admin",
        email="flow_admin@apex-erp.test",
        full_name="Flow Admin",
        password=STRONG_PASSWORD,
    )
    proc_user = User.objects.create_user(
        username="flow_proc",
        email="flow_proc@apex-erp.test",
        full_name="Flow Procurement",
        password=STRONG_PASSWORD,
        role=UserRole.PROCUREMENT,
    )
    mgr_user = User.objects.create_user(
        username="flow_mgr",
        email="flow_mgr@apex-erp.test",
        full_name="Flow Manager",
        password=STRONG_PASSWORD,
        role=UserRole.MANAGER,
    )
    wh_user = User.objects.create_user(
        username="flow_wh",
        email="flow_wh@apex-erp.test",
        full_name="Flow Warehouse",
        password=STRONG_PASSWORD,
        role=UserRole.WAREHOUSE,
    )
    prod_user = User.objects.create_user(
        username="flow_prod",
        email="flow_prod@apex-erp.test",
        full_name="Flow Production",
        password=STRONG_PASSWORD,
        role=UserRole.PRODUCTION,
    )
    sales_user = User.objects.create_user(
        username="flow_sales",
        email="flow_sales@apex-erp.test",
        full_name="Flow Sales",
        password=STRONG_PASSWORD,
        role=UserRole.SALES,
    )
    fin_user = User.objects.create_user(
        username="flow_fin",
        email="flow_fin@apex-erp.test",
        full_name="Flow Finance",
        password=STRONG_PASSWORD,
        role=UserRole.FINANCE,
    )

    # 1. Seed fresh database including opening stock posted to GL (DR Inventory / CR 3000).
    call_command("seed_demo_data", actor_username=admin.username)
    wh = list_warehouses(company_code="DEFAULT").get(code="WH-MAIN")
    products = {p.sku: p for p in list_products(company_code="DEFAULT")}
    oak = products["OAK-PLANK-8FT"]
    chair = products["OAK-DINING-CHAIR"]
    supplier = list_suppliers(company_code="DEFAULT").get(code="SUP-TIMBER")
    customer = list_customers(company_code="DEFAULT").get(code="CUST-NORDIC")
    chair_bom = list_boms(company_code="DEFAULT", product_id=chair.id, active_only=True).first()

    # 2. Procurement: Requisition -> Submit -> Approve (SoD) -> Convert PO -> Receive Goods
    req = create_purchase_requisition(
        actor=proc_user,
        warehouse_id=wh.id,
        reason="Replenish oak planks",
        lines=[{"product_id": oak.id, "quantity": Decimal("10.0000")}],
    )
    submit_requisition(actor=proc_user, requisition=req)
    approve_requisition(actor=mgr_user, requisition=req)
    po = convert_requisition_to_po(actor=proc_user, requisition=req, supplier_id=supplier.id)
    issue_purchase_order(actor=mgr_user, purchase_order=po)
    receive_purchase_order(
        actor=wh_user,
        purchase_order=po,
        idempotency_key="flow-gr-1",
        receipt_number="GR-FLOW-001",
        lines=[{"po_line_id": po.lines.first().id, "quantity_received": "10.0000"}],
    )

    # Also receive 4 oak planks via a second PO at $32.00 to exercise moving-average update.
    po2 = create_purchase_order(
        actor=proc_user,
        supplier_id=supplier.id,
        warehouse_id=wh.id,
        lines=[
            {"product_id": oak.id, "quantity_ordered": Decimal("4.0000"), "unit_cost": "32.0000"}
        ],
    )
    issue_purchase_order(actor=mgr_user, purchase_order=po2)
    receive_purchase_order(
        actor=wh_user,
        purchase_order=po2,
        idempotency_key="flow-gr-2",
        receipt_number="GR-FLOW-002",
        lines=[{"po_line_id": po2.lines.first().id, "quantity_received": "4.0000"}],
    )

    # 3. Manufacturing: Work Order from seeded chair BOM -> Release -> Produce (partial + final)
    wo = create_work_order(
        actor=prod_user,
        product_id=chair.id,
        warehouse_id=wh.id,
        bom_id=chair_bom.id,
        quantity_planned=Decimal("4.0000"),
    )
    release_work_order(actor=prod_user, work_order=wo)
    record_production(
        actor=prod_user,
        work_order=wo,
        quantity_produced=Decimal("1.0000"),
        idempotency_key="flow-prod-1",
    )
    record_production(
        actor=prod_user,
        work_order=wo,
        quantity_produced=Decimal("3.0000"),
        idempotency_key="flow-prod-2",
    )

    # 4. Sales: Order 5 chairs -> Dispatch
    _, so_payload, _ = create_sales_order(
        actor=sales_user,
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "5.0000"}],
        idempotency_key="flow-so-1",
    )
    so = SalesOrder.objects.get(id=so_payload["id"])
    dispatch_sales_order(actor=wh_user, order=so)

    # 5. Invoicing & Full Payment (partial + final)
    _, inv_payload, _ = create_invoice_from_sales_order(
        actor=fin_user,
        sales_order_id=so.id,
        idempotency_key="flow-inv-1",
    )
    invoice = Invoice.objects.get(id=inv_payload["id"])
    first_pay = Decimal("500.00")
    remaining_pay = invoice.total_amount - first_pay

    record_customer_payment(
        actor=fin_user,
        invoice=invoice,
        amount=first_pay,
        idempotency_key="flow-pay-1",
        reference="WIRE-PARTIAL",
    )
    record_customer_payment(
        actor=fin_user,
        invoice=invoice,
        amount=remaining_pay,
        idempotency_key="flow-pay-2",
        reference="WIRE-FINAL",
    )

    # --- INVARIANT ASSERTIONS ---
    # (a) Trial balance balances.
    tb = get_trial_balance(company_code="DEFAULT")
    assert tb["is_balanced"] is True
    assert tb["grand_total_debit"] == tb["grand_total_credit"]
    assert tb["grand_total_debit"] > Decimal("0.00")

    # (b) Inventory sub-ledger equals GL inventory accounts.
    val_report = get_inventory_valuation_report(company_code="DEFAULT")
    assert val_report["is_reconciled"] is True
    assert val_report["variance"] == Decimal("0.00")
    assert val_report["subledger_total_value"] == val_report["gl_total_inventory_balance"]
    for bal in StockBalance.objects.filter(company_code="DEFAULT"):
        approx_val = (bal.quantity_on_hand * bal.average_unit_cost).quantize(Decimal("0.01"))
        assert abs(bal.inventory_value - approx_val) <= Decimal("0.05")

    # (c) AR is zero after full payment.
    ar_acc = fin_user and ensure_default_chart_of_accounts(company_code="DEFAULT")[
        AccountCode.ACCOUNTS_RECEIVABLE
    ]
    ar_ledger = get_account_ledger(company_code="DEFAULT", account=ar_acc)
    assert ar_ledger["closing_balance"] == Decimal("0.00")
    ar_aging = get_ar_aging(company_code="DEFAULT")
    assert ar_aging["total_ar"] == Decimal("0.00")
    invoice.refresh_from_db()
    assert invoice.status == InvoiceStatus.PAID
    assert invoice.balance_due == Decimal("0.00")

    # (d) Every single posted JournalEntry in DB is individually balanced and non-zero.
    entries = JournalEntry.objects.prefetch_related("lines").filter(company_code="DEFAULT")
    assert entries.count() > 0
    for entry in entries:
        dr = sum((ln.debit for ln in entry.lines.all()), Decimal("0.00"))
        cr = sum((ln.credit for ln in entry.lines.all()), Decimal("0.00"))
        assert dr == cr
        assert dr > Decimal("0.00")
