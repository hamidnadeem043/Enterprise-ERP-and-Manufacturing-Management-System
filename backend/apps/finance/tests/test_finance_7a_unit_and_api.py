"""Unit, API, automatic posting, rollback, period, reversal, and RBAC tests for Phase 7a."""
import calendar
from datetime import date
from decimal import Decimal

from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.utils import timezone
import pytest
from rest_framework.test import APIClient, APIRequestFactory

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog
from apps.finance.models import (
    Account,
    AccountCode,
    AccountingPeriodStatus,
    AccountType,
    JournalEntry,
    JournalEntryStatus,
    NormalBalance,
)
from apps.finance.permissions import FinancePermission
from apps.finance.services import (
    AccountingPostingError,
    ClosedAccountingPeriodError,
    DuplicatePostingError,
    InvalidPeriodTransitionError,
    close_accounting_period,
    create_accounting_period,
    ensure_default_chart_of_accounts,
    post_automatic_journal_entry,
    reconcile_inventory_subledger_to_gl,
    reopen_accounting_period,
    reverse_journal_entry,
)
from apps.inventory.models import ProductType, StockBalance
from apps.inventory.selectors import derive_stock_from_ledger
from apps.inventory.services import (
    adjust_stock,
    create_product,
    create_warehouse,
    record_stock_receipt,
)
from apps.manufacturing.models import WorkOrderStatus
from apps.manufacturing.services import (
    create_bom,
    create_work_order,
    record_production,
    release_work_order,
)
from apps.procurement.models import GoodsReceipt, PurchaseOrderStatus
from apps.procurement.services import (
    create_purchase_order,
    create_supplier,
    issue_purchase_order,
    receive_purchase_order,
)
from apps.sales.models import SalesOrderStatus
from apps.sales.services import create_customer, create_sales_order, dispatch_sales_order

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture
def finance_setup(db):
    users = {
        role: User.objects.create_user(
            username=f"fin7a_{role}",
            email=f"fin7a_{role}@apex-erp.test",
            full_name=f"Fin7a {role.capitalize()}",
            password=STRONG_PASSWORD,
            role=role,
        )
        for role in UserRole.values
    }
    wh = create_warehouse(
        actor=users[UserRole.WAREHOUSE],
        code="WH-FIN7A",
        name="Finance Plant",
    )
    oak = create_product(
        actor=users[UserRole.WAREHOUSE],
        sku="OAK-FIN7A",
        name="White Oak Plank",
        product_type=ProductType.RAW_MATERIAL,
        unit_cost=Decimal("20.0000"),
    )
    chair = create_product(
        actor=users[UserRole.WAREHOUSE],
        sku="CHAIR-FIN7A",
        name="Oak Dining Chair",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("60.0000"),
        unit_price=Decimal("180.00"),
    )
    supplier = create_supplier(
        actor=users[UserRole.PROCUREMENT],
        code="SUP-FIN7A",
        name="Northern Timber",
    )
    customer = create_customer(
        actor=users[UserRole.SALES],
        code="CUST-FIN7A",
        name="Nordic Retailers",
    )
    accounts = ensure_default_chart_of_accounts(company_code="DEFAULT")
    today = timezone.localdate()
    last_day = calendar.monthrange(today.year, today.month)[1]
    period = create_accounting_period(
        actor=users[UserRole.FINANCE],
        name=f"{today.year:04d}-{today.month:02d}",
        start_date=date(today.year, today.month, 1),
        end_date=date(today.year, today.month, last_day),
    )
    return {
        "users": users,
        "finance_user": users[UserRole.FINANCE],
        "manager_user": users[UserRole.MANAGER],
        "wh_user": users[UserRole.WAREHOUSE],
        "proc_user": users[UserRole.PROCUREMENT],
        "prod_user": users[UserRole.PRODUCTION],
        "sales_user": users[UserRole.SALES],
        "admin_user": users[UserRole.ADMIN],
        "warehouse": wh,
        "oak": oak,
        "chair": chair,
        "supplier": supplier,
        "customer": customer,
        "accounts": accounts,
        "period": period,
    }


@pytest.mark.django_db
def test_chart_of_accounts_seeding_is_idempotent_with_types_and_normal_balances(finance_setup):
    ensure_default_chart_of_accounts(company_code="DEFAULT")
    accounts = {a.code: a for a in Account.objects.filter(company_code="DEFAULT")}
    assert len(accounts) == 10

    expected = {
        AccountCode.CASH: (AccountType.ASSET, NormalBalance.DEBIT),
        AccountCode.ACCOUNTS_RECEIVABLE: (AccountType.ASSET, NormalBalance.DEBIT),
        AccountCode.RAW_MATERIAL_INVENTORY: (AccountType.ASSET, NormalBalance.DEBIT),
        AccountCode.FINISHED_GOODS_INVENTORY: (AccountType.ASSET, NormalBalance.DEBIT),
        AccountCode.GRNI: (AccountType.LIABILITY, NormalBalance.CREDIT),
        AccountCode.SALES_TAX_PAYABLE: (AccountType.LIABILITY, NormalBalance.CREDIT),
        AccountCode.OPENING_BALANCE_EQUITY: (AccountType.EQUITY, NormalBalance.CREDIT),
        AccountCode.REVENUE: (AccountType.REVENUE, NormalBalance.CREDIT),
        AccountCode.COGS: (AccountType.EXPENSE, NormalBalance.DEBIT),
        AccountCode.INVENTORY_ADJUSTMENT: (AccountType.EXPENSE, NormalBalance.DEBIT),
    }
    for code, (acc_type, normal) in expected.items():
        assert accounts[code].account_type == acc_type
        assert accounts[code].normal_balance == normal


@pytest.mark.django_db
def test_accounting_period_close_reopen_overlap_and_audit(finance_setup):
    fin_user = finance_setup["finance_user"]
    mgr_user = finance_setup["manager_user"]
    admin_user = finance_setup["admin_user"]
    period = finance_setup["period"]

    # Overlapping period creation is rejected.
    with pytest.raises(InvalidPeriodTransitionError):
        create_accounting_period(
            actor=fin_user,
            name="OVERLAP",
            start_date=period.start_date,
            end_date=period.end_date,
        )

    client = APIClient()
    # Admin cannot close or reopen accounting periods (only manager or finance).
    client.force_authenticate(user=admin_user)
    assert client.post(f"/api/v1/finance/periods/{period.id}/close/").status_code == 403

    # Finance closes period -> audited.
    client.force_authenticate(user=fin_user)
    close_resp = client.post(f"/api/v1/finance/periods/{period.id}/close/")
    assert close_resp.status_code == 200
    assert close_resp.json()["status"] == AccountingPeriodStatus.CLOSED
    assert AuditLog.objects.filter(
        action="finance.period_closed", target_id=str(period.id)
    ).exists()

    # Cannot close an already closed period.
    assert client.post(f"/api/v1/finance/periods/{period.id}/close/").status_code == 409

    # Manager reopens period -> audited.
    client.force_authenticate(user=mgr_user)
    reopen_resp = client.post(f"/api/v1/finance/periods/{period.id}/reopen/")
    assert reopen_resp.status_code == 200
    assert reopen_resp.json()["status"] == AccountingPeriodStatus.OPEN
    assert AuditLog.objects.filter(
        action="finance.period_reopened", target_id=str(period.id)
    ).exists()


@pytest.mark.django_db
def test_automatic_gl_postings_across_receipt_production_dispatch_and_idempotency(finance_setup):
    wh = finance_setup["warehouse"]
    oak = finance_setup["oak"]
    chair = finance_setup["chair"]
    supplier = finance_setup["supplier"]
    customer = finance_setup["customer"]
    proc_user = finance_setup["proc_user"]
    wh_user = finance_setup["wh_user"]
    prod_user = finance_setup["prod_user"]
    sales_user = finance_setup["sales_user"]
    fin_user = finance_setup["finance_user"]

    # 1. PO + Goods Receipt -> 10 OAK @ $22.00 = $220.00 -> DR Raw Inv (1200) / CR GRNI (2000).
    po = create_purchase_order(
        actor=proc_user,
        supplier_id=supplier.id,
        warehouse_id=wh.id,
        lines=[
            {"product_id": oak.id, "quantity_ordered": Decimal("10.0000"), "unit_cost": "22.0000"}
        ],
    )
    issue_purchase_order(actor=finance_setup["manager_user"], purchase_order=po)
    po_line = po.lines.first()
    _, gr_payload, _ = receive_purchase_order(
        actor=wh_user,
        purchase_order=po,
        idempotency_key="gr-fin-7a-1",
        receipt_number="GR-FIN7A-001",
        lines=[{"po_line_id": po_line.id, "quantity_received": "10.0000"}],
    )
    gr_je = JournalEntry.objects.get(
        source_type="procurement.GoodsReceipt",
        source_id=str(gr_payload["id"]),
        event="goods_receipt",
    )
    assert gr_je.status == JournalEntryStatus.POSTED
    gr_lines = {ln.account.code: (ln.debit, ln.credit) for ln in gr_je.lines.all()}
    assert gr_lines[AccountCode.RAW_MATERIAL_INVENTORY] == (Decimal("220.00"), Decimal("0.00"))
    assert gr_lines[AccountCode.GRNI] == (Decimal("0.00"), Decimal("220.00"))

    # Duplicate automatic posting call with same (source_type, source_id, event) is idempotent.
    dup_entry, created = post_automatic_journal_entry(
        actor=wh_user,
        source_type="procurement.GoodsReceipt",
        source_id=str(gr_payload["id"]),
        event="goods_receipt",
        description="Duplicate attempt",
        lines=[
            {"account_code": AccountCode.RAW_MATERIAL_INVENTORY, "debit": Decimal("220.00")},
            {"account_code": AccountCode.GRNI, "credit": Decimal("220.00")},
        ],
    )
    assert created is False
    assert dup_entry.id == gr_je.id

    # 2. Manufacturing Production -> 2 CHAIR each needing 3 OAK (6 * $22 = $132) -> DR FG / CR Raw.
    create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[{"component_id": oak.id, "quantity_per_unit": Decimal("3.0000")}],
    )
    wo = create_work_order(
        actor=prod_user,
        product_id=chair.id,
        warehouse_id=wh.id,
        quantity_planned=Decimal("2.0000"),
    )
    release_work_order(actor=prod_user, work_order=wo)
    _, prod_payload, _ = record_production(
        actor=prod_user,
        work_order=wo,
        quantity_produced=Decimal("2.0000"),
        idempotency_key="prod-fin-7a-1",
    )
    prod_je = JournalEntry.objects.get(
        source_type="manufacturing.ProductionRecord",
        source_id=str(prod_payload["id"]),
        event="production_receipt",
    )
    prod_lines = {ln.account.code: (ln.debit, ln.credit) for ln in prod_je.lines.all()}
    assert prod_lines[AccountCode.FINISHED_GOODS_INVENTORY] == (
        Decimal("132.00"),
        Decimal("0.00"),
    )
    assert prod_lines[AccountCode.RAW_MATERIAL_INVENTORY] == (Decimal("0.00"), Decimal("132.00"))

    # 3. Sales Dispatch -> 1 CHAIR @ moving avg $66.00 -> DR COGS (5000) / CR FG (1210).
    _, so_payload, _ = create_sales_order(
        actor=sales_user,
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "1.0000"}],
        idempotency_key="so-fin-7a-1",
    )
    from apps.sales.models import SalesOrder

    so = SalesOrder.objects.get(id=so_payload["id"])
    dispatch_sales_order(actor=wh_user, order=so)

    dispatch_je = JournalEntry.objects.get(
        source_type="sales.SalesOrder",
        source_id=str(so.id),
        event="sales_dispatch",
    )
    disp_lines = {ln.account.code: (ln.debit, ln.credit) for ln in dispatch_je.lines.all()}
    assert disp_lines[AccountCode.COGS] == (Decimal("66.00"), Decimal("0.00"))
    assert disp_lines[AccountCode.FINISHED_GOODS_INVENTORY] == (
        Decimal("0.00"),
        Decimal("66.00"),
    )

    # 4. Reversal creates opposite posted entry, leaves original intact, blocks double reversal.
    client = APIClient()
    client.force_authenticate(user=fin_user)
    rev_resp = client.post(
        f"/api/v1/finance/journal-entries/{dispatch_je.id}/reverse/",
        {"reason": "Test correction"},
        format="json",
    )
    assert rev_resp.status_code == 201
    rev_data = rev_resp.json()
    assert rev_data["reversed_entry"] == str(dispatch_je.id)
    rev_lines = {ln["account_code"]: (ln["debit"], ln["credit"]) for ln in rev_data["lines"]}
    assert rev_lines[AccountCode.COGS] == ("0.00", "66.00")
    assert rev_lines[AccountCode.FINISHED_GOODS_INVENTORY] == ("66.00", "0.00")
    assert AuditLog.objects.filter(
        action="finance.journal_reversed", target_id=str(dispatch_je.id)
    ).exists()

    with pytest.raises(DuplicatePostingError):
        reverse_journal_entry(actor=fin_user, entry=dispatch_je)


@pytest.mark.django_db
def test_closed_period_rejects_posting_and_rolls_back_business_operations(finance_setup):
    wh = finance_setup["warehouse"]
    oak = finance_setup["oak"]
    chair = finance_setup["chair"]
    supplier = finance_setup["supplier"]
    customer = finance_setup["customer"]
    proc_user = finance_setup["proc_user"]
    wh_user = finance_setup["wh_user"]
    prod_user = finance_setup["prod_user"]
    sales_user = finance_setup["sales_user"]
    fin_user = finance_setup["finance_user"]
    period = finance_setup["period"]

    # Seed open-period fixtures while period is OPEN.
    po = create_purchase_order(
        actor=proc_user,
        supplier_id=supplier.id,
        warehouse_id=wh.id,
        lines=[
            {"product_id": oak.id, "quantity_ordered": Decimal("10.0000"), "unit_cost": "20.0000"}
        ],
    )
    issue_purchase_order(actor=finance_setup["manager_user"], purchase_order=po)
    po_line = po.lines.first()

    record_stock_receipt(actor=wh_user, product=oak, warehouse=wh, quantity=Decimal("10.0000"))
    record_stock_receipt(actor=wh_user, product=chair, warehouse=wh, quantity=Decimal("5.0000"))
    create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[{"component_id": oak.id, "quantity_per_unit": Decimal("2.0000")}],
    )
    wo = create_work_order(
        actor=prod_user,
        product_id=chair.id,
        warehouse_id=wh.id,
        quantity_planned=Decimal("2.0000"),
    )
    release_work_order(actor=prod_user, work_order=wo)
    _, so_payload, _ = create_sales_order(
        actor=sales_user,
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "1.0000"}],
        idempotency_key="so-closed-rollback-1",
    )
    from apps.sales.models import SalesOrder

    so = SalesOrder.objects.get(id=so_payload["id"])

    # Close the accounting period.
    close_accounting_period(actor=fin_user, period=period)

    # 1. PO receipt into closed period fails AND rolls back stock, PO line, and GoodsReceipt.
    with pytest.raises(ClosedAccountingPeriodError):
        receive_purchase_order(
            actor=wh_user,
            purchase_order=po,
            idempotency_key="gr-closed-rollback",
            receipt_number="GR-CLOSED-001",
            lines=[{"po_line_id": po_line.id, "quantity_received": "5.0000"}],
        )
    po.refresh_from_db()
    po_line.refresh_from_db()
    assert po.status == PurchaseOrderStatus.ISSUED
    assert po_line.quantity_received == Decimal("0.0000")
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal(
        "10.0000"
    )
    assert not GoodsReceipt.objects.filter(receipt_number="GR-CLOSED-001").exists()

    # 2. Production into closed period fails AND rolls back raw consumption and FG receipt.
    with pytest.raises(ClosedAccountingPeriodError):
        record_production(
            actor=prod_user,
            work_order=wo,
            quantity_produced=Decimal("1.0000"),
            idempotency_key="prod-closed-rollback",
        )
    wo.refresh_from_db()
    assert wo.status == WorkOrderStatus.RELEASED
    assert wo.quantity_produced == Decimal("0.0000")
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == Decimal(
        "10.0000"
    )
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_reserved == Decimal(
        "4.0000"
    )
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_on_hand == Decimal(
        "5.0000"
    )

    # 3. Sales dispatch into closed period fails AND rolls back stock & SalesOrder status.
    with pytest.raises(ClosedAccountingPeriodError):
        dispatch_sales_order(actor=wh_user, order=so)
    so.refresh_from_db()
    assert so.status == SalesOrderStatus.RESERVED
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_on_hand == Decimal(
        "5.0000"
    )
    assert StockBalance.objects.get(product=chair, warehouse=wh).quantity_reserved == Decimal(
        "1.0000"
    )

    # Validation check: unbalanced manual/auto call rejects before DB touch.
    reopen_accounting_period(actor=fin_user, period=period)
    with pytest.raises(AccountingPostingError):
        post_automatic_journal_entry(
            actor=fin_user,
            source_type="test",
            source_id="1",
            event="bad",
            description="Unbalanced",
            lines=[
                {"account_code": AccountCode.CASH, "debit": Decimal("10.00")},
                {"account_code": AccountCode.REVENUE, "credit": Decimal("9.00")},
            ],
        )


@pytest.mark.django_db
@pytest.mark.parametrize("role", UserRole.values)
def test_finance_7a_rbac_and_cross_company_idor(finance_setup, role):
    user = finance_setup["users"][role]
    period = finance_setup["period"]
    client = APIClient()
    client.force_authenticate(user=user)

    can_read = role in (UserRole.FINANCE, UserRole.MANAGER, UserRole.ADMIN)
    can_write = role in (UserRole.FINANCE, UserRole.MANAGER)

    assert client.get("/api/v1/finance/accounts/").status_code == (200 if can_read else 403)
    assert client.get("/api/v1/finance/periods/").status_code == (200 if can_read else 403)
    assert client.get("/api/v1/finance/journal-entries/").status_code == (200 if can_read else 403)
    assert client.post("/api/v1/finance/accounts/seed/").status_code == (200 if can_write else 403)
    assert client.post(f"/api/v1/finance/periods/{period.id}/close/").status_code == (
        200 if can_write else 403
    )

    if role == UserRole.ADMIN:
        other_fin = User.objects.create_user(
            username="other_fin_user",
            email="other_fin@other-co.test",
            full_name="Other Co Finance",
            password=STRONG_PASSWORD,
            role=UserRole.FINANCE,
            company_code="OTHER_CO",
        )
        other_client = APIClient()
        other_client.force_authenticate(user=other_fin)
        acct = finance_setup["accounts"][AccountCode.CASH]
        assert other_client.get(f"/api/v1/finance/accounts/{acct.id}/").status_code == 404
        assert other_client.get(f"/api/v1/finance/periods/{period.id}/").status_code == 404
        assert (
            other_client.post(f"/api/v1/finance/periods/{period.id}/reopen/").status_code == 404
        )


@pytest.mark.django_db
def test_finance_permission_direct_and_api_period_creation(finance_setup):
    perm = FinancePermission()
    factory = APIRequestFactory()
    fin_user = finance_setup["finance_user"]
    period = finance_setup["period"]

    anon_req = factory.get("/api/v1/finance/accounts/")
    anon_req.user = AnonymousUser()
    assert perm.has_permission(anon_req, SimpleNamespace()) is False

    unsafe_req = factory.delete("/api/v1/finance/accounts/")
    unsafe_req.user = fin_user
    assert perm.has_permission(unsafe_req, SimpleNamespace()) is False
    assert perm.has_object_permission(unsafe_req, SimpleNamespace(), period) is False

    read_req = factory.get("/api/v1/finance/periods/")
    read_req.user = fin_user
    assert perm.has_object_permission(read_req, SimpleNamespace(), period) is True
    assert (
        perm.has_object_permission(
            read_req, SimpleNamespace(), SimpleNamespace(company_code="OTHER_CO")
        )
        is False
    )

    client = APIClient()
    assert client.get("/api/v1/finance/accounts/").status_code == 401
    client.force_authenticate(user=fin_user)
    next_year = period.end_date.year + 1
    create_resp = client.post(
        "/api/v1/finance/periods/",
        {
            "name": f"{next_year}-01",
            "start_date": f"{next_year}-01-01",
            "end_date": f"{next_year}-01-31",
        },
        format="json",
    )
    assert create_resp.status_code == 201


@pytest.mark.django_db
def test_inventory_subledger_reconciles_to_gl_across_receipts_adjustments_prod_dispatch(
    finance_setup,
):
    """Every stock-mutating path posts to GL atomically and reconciles to the cent."""
    wh = finance_setup["warehouse"]
    oak = finance_setup["oak"]
    chair = finance_setup["chair"]
    supplier = finance_setup["supplier"]
    customer = finance_setup["customer"]
    wh_user = finance_setup["wh_user"]
    proc_user = finance_setup["proc_user"]
    mgr_user = finance_setup["manager_user"]
    prod_user = finance_setup["prod_user"]
    sales_user = finance_setup["sales_user"]

    # 1. Direct manual receipt via API -> DR 1200 Raw Inv, CR 3000 Opening Balance Equity.
    wh_client = APIClient()
    wh_client.force_authenticate(user=wh_user)
    manual_rcpt = wh_client.post(
        "/api/v1/inventory/receipts/",
        {
            "product_id": str(oak.id),
            "warehouse_id": str(wh.id),
            "quantity": "2.0000",
            "unit_cost": "19.5000",
            "notes": "Opening shelf stock",
        },
        format="json",
    )
    assert manual_rcpt.status_code == 201
    manual_tx_id = manual_rcpt.json()["transaction"]["id"]
    manual_je = JournalEntry.objects.get(
        source_type="inventory.InventoryTransaction",
        source_id=manual_tx_id,
        event="manual_receipt",
    )
    m_lines = {ln.account.code: (ln.debit, ln.credit) for ln in manual_je.lines.all()}
    assert m_lines[AccountCode.RAW_MATERIAL_INVENTORY] == (Decimal("39.00"), Decimal("0.00"))
    assert m_lines[AccountCode.OPENING_BALANCE_EQUITY] == (Decimal("0.00"), Decimal("39.00"))

    # 2. Purchase Order goods receipt at a different price -> moving avg + DR 1200 / CR 2000.
    po = create_purchase_order(
        actor=proc_user,
        supplier_id=supplier.id,
        warehouse_id=wh.id,
        lines=[
            {"product_id": oak.id, "quantity_ordered": Decimal("6.0000"), "unit_cost": "25.0000"}
        ],
    )
    issue_purchase_order(actor=mgr_user, purchase_order=po)
    receive_purchase_order(
        actor=wh_user,
        purchase_order=po,
        idempotency_key="recon-gr-1",
        receipt_number="GR-RECON-001",
        lines=[{"po_line_id": po.lines.first().id, "quantity_received": "6.0000"}],
    )

    # 3. Positive and negative stock adjustments -> CR/DR 5100 Inventory Adjustment.
    pos_adj_tx, _ = adjust_stock(
        actor=wh_user, product=oak, warehouse=wh, quantity_delta=Decimal("1.0000"),
        notes="Found 1 plank during cycle count",
    )
    pos_je = JournalEntry.objects.get(
        source_type="inventory.InventoryTransaction",
        source_id=str(pos_adj_tx.id),
        event="stock_adjustment",
    )
    assert {ln.account.code: (ln.debit, ln.credit) for ln in pos_je.lines.all()}[
        AccountCode.INVENTORY_ADJUSTMENT
    ] == (Decimal("0.00"), pos_adj_tx.total_cost)

    neg_adj_tx, _ = adjust_stock(
        actor=wh_user, product=oak, warehouse=wh, quantity_delta=Decimal("-1.0000"),
        notes="Damaged plank write-off",
    )
    neg_je = JournalEntry.objects.get(
        source_type="inventory.InventoryTransaction",
        source_id=str(neg_adj_tx.id),
        event="stock_adjustment",
    )
    assert {ln.account.code: (ln.debit, ln.credit) for ln in neg_je.lines.all()}[
        AccountCode.INVENTORY_ADJUSTMENT
    ] == (neg_adj_tx.total_cost, Decimal("0.00"))

    # 4. Partial production -> 2 of 4 chairs (BOM: 2 OAK each -> consumes 4 OAK).
    create_bom(
        actor=prod_user,
        product_id=chair.id,
        lines=[{"component_id": oak.id, "quantity_per_unit": Decimal("2.0000")}],
    )
    wo = create_work_order(
        actor=prod_user, product_id=chair.id, warehouse_id=wh.id, quantity_planned=Decimal("4.0000")
    )
    release_work_order(actor=prod_user, work_order=wo)
    record_production(
        actor=prod_user, work_order=wo, quantity_produced=Decimal("2.0000"),
        idempotency_key="recon-prod-1",
    )

    # 5. Sales dispatch of 1 chair at moving average cost.
    _, so_payload, _ = create_sales_order(
        actor=sales_user,
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "1.0000"}],
        idempotency_key="recon-so-1",
    )
    from apps.sales.models import SalesOrder

    dispatch_sales_order(actor=wh_user, order=SalesOrder.objects.get(id=so_payload["id"]))

    # Verify StockBalance.inventory_value == derived total_cost & GL matches to the exact cent.
    for prod in (oak, chair):
        bal = StockBalance.objects.get(product=prod, warehouse=wh)
        derived = derive_stock_from_ledger(
            company_code="DEFAULT", product_id=prod.id, warehouse_id=wh.id
        )
        assert bal.inventory_value == derived["inventory_value"]

    recon = reconcile_inventory_subledger_to_gl(company_code="DEFAULT")
    assert recon["variance"] == Decimal("0.00")
    assert recon["is_reconciled"] is True

    # Closed period blocks direct receipt & stock adjustment and rolls back cleanly.
    period = finance_setup["period"]
    close_accounting_period(actor=finance_setup["finance_user"], period=period)
    oak_qty_before = StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand
    with pytest.raises(ClosedAccountingPeriodError):
        record_stock_receipt(actor=wh_user, product=oak, warehouse=wh, quantity=Decimal("1.0000"))
    with pytest.raises(ClosedAccountingPeriodError):
        adjust_stock(
            actor=wh_user, product=oak, warehouse=wh, quantity_delta=Decimal("1.0000"),
            notes="Should roll back",
        )
    assert StockBalance.objects.get(product=oak, warehouse=wh).quantity_on_hand == oak_qty_before


@pytest.mark.django_db
def test_finance_selectors_filter_parameters(finance_setup):
    """Exercise filter parameters across accounts, periods, and journal-entries endpoints."""
    fin_client = APIClient()
    fin_client.force_authenticate(user=finance_setup["finance_user"])
    period = finance_setup["period"]

    post_automatic_journal_entry(
        actor=finance_setup["finance_user"],
        source_type="test.FilterSource",
        source_id="flt-1",
        event="flt_event",
        description="Filter test entry",
        lines=[
            {"account_code": AccountCode.CASH, "debit": Decimal("10.00")},
            {"account_code": AccountCode.REVENUE, "credit": Decimal("10.00")},
        ],
    )

    assert (
        len(fin_client.get("/api/v1/finance/accounts/?account_type=asset").json()["results"]) == 4
    )
    assert len(fin_client.get("/api/v1/finance/periods/?status=open").json()["results"]) == 1
    assert len(fin_client.get("/api/v1/finance/periods/?status=closed").json()["results"]) == 0
    je_resp = fin_client.get(
        f"/api/v1/finance/journal-entries/?status=posted&source_type=test.FilterSource"
        f"&event=flt_event&period_id={period.id}"
    )
    assert je_resp.status_code == 200
    assert len(je_resp.json()["results"]) == 1
