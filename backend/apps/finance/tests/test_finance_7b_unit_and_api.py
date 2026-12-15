"""Unit, API, invoicing, tax, void, payment, manual SoD, reports, and RBAC tests for Phase 7b."""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.test import override_settings
from django.utils import timezone
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.models import AuditLog
from apps.finance.models import (
    AccountCode,
    Invoice,
    InvoiceStatus,
    JournalEntry,
    JournalEntryStatus,
)
from apps.finance.services import (
    create_accounting_period,
    ensure_default_chart_of_accounts,
)
from apps.inventory.models import ProductType
from apps.inventory.services import create_product, create_warehouse, record_stock_receipt
from apps.sales.models import SalesOrder
from apps.sales.services import create_customer, create_sales_order, dispatch_sales_order

STRONG_PASSWORD = "Timber!Factory#2026$Secure"


@pytest.fixture
def finance_7b_setup(db):
    users = {
        role: User.objects.create_user(
            username=f"fin7b_{role}",
            email=f"fin7b_{role}@apex-erp.test",
            full_name=f"Fin7b {role.capitalize()}",
            password=STRONG_PASSWORD,
            role=role,
        )
        for role in UserRole.values
    }
    ensure_default_chart_of_accounts(company_code="DEFAULT")
    today = timezone.localdate()
    last_day = calendar.monthrange(today.year, today.month)[1]
    period = create_accounting_period(
        actor=users[UserRole.FINANCE],
        name=f"{today.year:04d}-{today.month:02d}",
        start_date=date(today.year, today.month, 1),
        end_date=date(today.year, today.month, last_day),
    )
    wh = create_warehouse(
        actor=users[UserRole.WAREHOUSE], code="WH-FIN7B", name="7b Dispatch WH"
    )
    chair = create_product(
        actor=users[UserRole.WAREHOUSE],
        sku="CHAIR-7B",
        name="Dining Chair 7B",
        product_type=ProductType.FINISHED_GOOD,
        unit_cost=Decimal("80.0000"),
        unit_price=Decimal("200.00"),
    )
    record_stock_receipt(
        actor=users[UserRole.WAREHOUSE],
        product=chair,
        warehouse=wh,
        quantity=Decimal("20.0000"),
        unit_cost=Decimal("80.0000"),
    )
    customer = create_customer(
        actor=users[UserRole.SALES], code="CUST-7B", name="Nordic 7B Retailers"
    )

    _, so_payload, _ = create_sales_order(
        actor=users[UserRole.SALES],
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "2.0000"}],
        idempotency_key="fin7b-so-1",
    )
    so_dispatched = SalesOrder.objects.get(id=so_payload["id"])
    dispatch_sales_order(actor=users[UserRole.WAREHOUSE], order=so_dispatched)

    _, so2_payload, _ = create_sales_order(
        actor=users[UserRole.SALES],
        customer_id=customer.id,
        warehouse_id=wh.id,
        lines=[{"product_id": chair.id, "quantity": "1.0000"}],
        idempotency_key="fin7b-so-2",
    )
    so_reserved = SalesOrder.objects.get(id=so2_payload["id"])

    return {
        "users": users,
        "finance_user": users[UserRole.FINANCE],
        "manager_user": users[UserRole.MANAGER],
        "admin_user": users[UserRole.ADMIN],
        "sales_user": users[UserRole.SALES],
        "wh_user": users[UserRole.WAREHOUSE],
        "period": period,
        "wh": wh,
        "chair": chair,
        "customer": customer,
        "so_dispatched": so_dispatched,
        "so_reserved": so_reserved,
    }


@pytest.mark.django_db
@override_settings(ERP_DEFAULT_TAX_RATE=Decimal("0.10"))
def test_invoice_tax_idempotency_partial_payment_and_reports(finance_7b_setup):
    fin_user = finance_7b_setup["finance_user"]
    chair = finance_7b_setup["chair"]
    so_dispatched = finance_7b_setup["so_dispatched"]
    so_reserved = finance_7b_setup["so_reserved"]

    client = APIClient()
    client.force_authenticate(user=fin_user)

    # Cannot invoice a RESERVED (undispatched) order.
    bad_inv = client.post(
        "/api/v1/finance/invoices/",
        {"sales_order_id": str(so_reserved.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY="inv-undispatched",
    )
    assert bad_inv.status_code == 409

    # Mutating product price after order must not change invoice price snapshot.
    chair.unit_price = Decimal("999.00")
    chair.save(update_fields=["unit_price"])

    # Invoice 2 chairs @ $200 = $400 subtotal + 10% tax $40 = $440 total.
    issue_dt = timezone.localdate()
    inv_body = {
        "sales_order_id": str(so_dispatched.id),
        "issue_date": str(issue_dt),
        "due_date": str(issue_dt - timedelta(days=5)) if False else str(issue_dt),
        "notes": "Order 1 invoice",
    }
    inv_resp = client.post(
        "/api/v1/finance/invoices/",
        inv_body,
        format="json",
        HTTP_IDEMPOTENCY_KEY="inv-key-1",
    )
    assert inv_resp.status_code == 201
    inv_data = inv_resp.json()
    assert inv_data["invoice_number"].startswith("INV-")
    assert inv_data["subtotal_amount"] == "400.00"
    assert inv_data["tax_amount"] == "40.00"
    assert inv_data["total_amount"] == "440.00"
    assert inv_data["balance_due"] == "440.00"
    assert AuditLog.objects.filter(
        action="finance.invoice_created", target_id=inv_data["id"]
    ).exists()

    # Check GL lines: DR 1100 AR 440.00, CR 4000 Revenue 400.00, CR 2100 Tax Payable 40.00.
    je = JournalEntry.objects.get(id=inv_data["journal_entry"])
    je_lines = {ln.account.code: (ln.debit, ln.credit) for ln in je.lines.all()}
    assert je_lines[AccountCode.ACCOUNTS_RECEIVABLE] == (Decimal("440.00"), Decimal("0.00"))
    assert je_lines[AccountCode.REVENUE] == (Decimal("0.00"), Decimal("400.00"))
    assert je_lines[AccountCode.SALES_TAX_PAYABLE] == (Decimal("0.00"), Decimal("40.00"))

    # Idempotent replay returns exact same invoice; different key on same order returns 409.
    replay = client.post(
        "/api/v1/finance/invoices/",
        inv_body,
        format="json",
        HTTP_IDEMPOTENCY_KEY="inv-key-1",
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == inv_data["id"]

    conflict = client.post(
        "/api/v1/finance/invoices/",
        {"sales_order_id": str(so_dispatched.id), "notes": "Changed notes"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="inv-key-1",
    )
    assert conflict.status_code == 409

    dup_order = client.post(
        "/api/v1/finance/invoices/",
        {"sales_order_id": str(so_dispatched.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY="inv-key-2",
    )
    assert dup_order.status_code == 409

    # Partial payment: $200.00 -> PARTIALLY_PAID, balance_due = $240.00.
    pay1 = client.post(
        "/api/v1/finance/payments/",
        {"invoice_id": inv_data["id"], "amount": "200.00", "reference": "WIRE-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="pay-key-1",
    )
    assert pay1.status_code == 201
    assert pay1.json()["payment_number"].startswith("PAY-")
    assert AuditLog.objects.filter(
        action="finance.payment_recorded", target_id=pay1.json()["id"]
    ).exists()

    # Payment replay returns same payment; payload conflict returns 409.
    pay1_replay = client.post(
        "/api/v1/finance/payments/",
        {"invoice_id": inv_data["id"], "amount": "200.00", "reference": "WIRE-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="pay-key-1",
    )
    assert pay1_replay.status_code == 201
    assert pay1_replay.json()["id"] == pay1.json()["id"]

    pay1_conflict = client.post(
        "/api/v1/finance/payments/",
        {"invoice_id": inv_data["id"], "amount": "210.00", "reference": "WIRE-1"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="pay-key-1",
    )
    assert pay1_conflict.status_code == 409

    # Overpayment ($250 > $240 balance) rejected 409; voiding partially paid invoice blocked 409.
    overpay = client.post(
        "/api/v1/finance/payments/",
        {"invoice_id": inv_data["id"], "amount": "250.00"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="pay-key-over",
    )
    assert overpay.status_code == 409
    assert overpay.json()["error"]["code"] == "overpayment_not_allowed"

    assert client.post(f"/api/v1/finance/invoices/{inv_data['id']}/void/").status_code == 409

    # Remaining $240.00 -> PAID, AR = 0.00.
    pay2 = client.post(
        "/api/v1/finance/payments/",
        {"invoice_id": inv_data["id"], "amount": "240.00", "reference": "WIRE-2"},
        format="json",
        HTTP_IDEMPOTENCY_KEY="pay-key-2",
    )
    assert pay2.status_code == 201
    inv_obj = Invoice.objects.get(id=inv_data["id"])
    assert inv_obj.status == InvoiceStatus.PAID
    assert inv_obj.balance_due == Decimal("0.00")

    # Reports: trial balance, account ledger, AR aging (0.00), inventory valuation.
    tb = client.get("/api/v1/finance/reports/trial-balance/")
    assert tb.status_code == 200
    assert tb.json()["is_balanced"] is True

    ar_ledger = client.get("/api/v1/finance/reports/account-ledger/?account_code=1100")
    assert ar_ledger.status_code == 200
    assert Decimal(str(ar_ledger.json()["closing_balance"])) == Decimal("0.00")

    aging = client.get("/api/v1/finance/reports/ar-aging/")
    assert aging.status_code == 200
    assert Decimal(str(aging.json()["total_ar"])) == Decimal("0.00")

    inv_val = client.get("/api/v1/finance/reports/inventory-valuation/")
    assert inv_val.status_code == 200
    assert inv_val.json()["is_reconciled"] is True


@pytest.mark.django_db
def test_invoice_void_posts_reversal_and_updates_ar_aging(finance_7b_setup):
    fin_user = finance_7b_setup["finance_user"]
    so_dispatched = finance_7b_setup["so_dispatched"]

    client = APIClient()
    client.force_authenticate(user=fin_user)

    past_issue = timezone.localdate() - timedelta(days=45)
    prior_end = finance_7b_setup["period"].start_date - timedelta(days=1)
    prior_start = min(past_issue, prior_end) - timedelta(days=10)
    create_accounting_period(
        actor=fin_user,
        name="PRIOR-AGING",
        start_date=prior_start,
        end_date=prior_end,
    )
    inv_resp = client.post(
        "/api/v1/finance/invoices/",
        {
            "sales_order_id": str(so_dispatched.id),
            "issue_date": str(past_issue),
            "due_date": str(past_issue + timedelta(days=10)),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="inv-void-1",
    )
    assert inv_resp.status_code == 201
    inv_id = inv_resp.json()["id"]

    # Check AR aging places 35-day-overdue invoice into days_31_60 bucket.
    aging_before = client.get("/api/v1/finance/reports/ar-aging/").json()
    assert Decimal(str(aging_before["buckets"]["days_31_60"])) == Decimal("400.00")

    # Void unpaid invoice -> posts reversal GL entry and clears AR to 0.
    void_resp = client.post(
        f"/api/v1/finance/invoices/{inv_id}/void/",
        {"reason": "Customer returned goods before delivery sign-off"},
        format="json",
    )
    assert void_resp.status_code == 200
    assert void_resp.json()["status"] == InvoiceStatus.VOID
    assert void_resp.json()["void_journal_entry"] is not None
    assert AuditLog.objects.filter(action="finance.invoice_voided", target_id=inv_id).exists()

    ar_ledger = client.get("/api/v1/finance/reports/account-ledger/?account_code=1100").json()
    assert Decimal(str(ar_ledger["closing_balance"])) == Decimal("0.00")


@pytest.mark.django_db
def test_manual_journal_workflow_and_separation_of_duties(finance_7b_setup):
    fin_user = finance_7b_setup["finance_user"]
    mgr_user = finance_7b_setup["manager_user"]

    fin_client = APIClient()
    fin_client.force_authenticate(user=fin_user)

    # Create DRAFT manual journal entry.
    create_resp = fin_client.post(
        "/api/v1/finance/journal-entries/",
        {
            "description": "Manual bank fee reclassification",
            "lines": [
                {"account_code": AccountCode.COGS, "debit": "25.00", "credit": "0.00"},
                {"account_code": AccountCode.CASH, "debit": "0.00", "credit": "25.00"},
            ],
        },
        format="json",
    )
    assert create_resp.status_code == 201
    je_id = create_resp.json()["id"]
    assert create_resp.json()["status"] == JournalEntryStatus.DRAFT
    assert create_resp.json()["is_manual"] is True

    # Cannot post before submitting.
    mgr_client = APIClient()
    mgr_client.force_authenticate(user=mgr_user)
    assert mgr_client.post(f"/api/v1/finance/journal-entries/{je_id}/post/").status_code == 409

    # Submit DRAFT -> SUBMITTED.
    sub_resp = fin_client.post(f"/api/v1/finance/journal-entries/{je_id}/submit/")
    assert sub_resp.status_code == 200
    assert sub_resp.json()["status"] == JournalEntryStatus.SUBMITTED
    assert AuditLog.objects.filter(
        action="finance.manual_journal_submitted", target_id=je_id
    ).exists()

    # Separation of duties: creator cannot post their own manual journal (403).
    self_post = fin_client.post(f"/api/v1/finance/journal-entries/{je_id}/post/")
    assert self_post.status_code == 403
    assert self_post.json()["error"]["code"] == "finance_separation_of_duties"

    # Manager posts -> POSTED and audited.
    post_resp = mgr_client.post(f"/api/v1/finance/journal-entries/{je_id}/post/")
    assert post_resp.status_code == 200
    assert post_resp.json()["status"] == JournalEntryStatus.POSTED
    assert AuditLog.objects.filter(
        action="finance.manual_journal_posted", target_id=je_id
    ).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("role", UserRole.values)
def test_finance_7b_rbac_and_cross_company_idor(finance_7b_setup, role):
    user = finance_7b_setup["users"][role]
    so_dispatched = finance_7b_setup["so_dispatched"]
    client = APIClient()
    client.force_authenticate(user=user)

    can_read = role in (UserRole.FINANCE, UserRole.MANAGER, UserRole.ADMIN)
    can_write = role in (UserRole.FINANCE, UserRole.MANAGER)

    assert client.get("/api/v1/finance/invoices/").status_code == (200 if can_read else 403)
    assert client.get("/api/v1/finance/payments/").status_code == (200 if can_read else 403)
    assert client.get("/api/v1/finance/reports/trial-balance/").status_code == (
        200 if can_read else 403
    )
    assert client.get("/api/v1/finance/reports/ar-aging/").status_code == (
        200 if can_read else 403
    )
    assert client.get("/api/v1/finance/reports/inventory-valuation/").status_code == (
        200 if can_read else 403
    )

    inv_post = client.post(
        "/api/v1/finance/invoices/",
        {"sales_order_id": str(so_dispatched.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=f"rbac-inv-{role}",
    )
    assert inv_post.status_code == (201 if can_write else 403)

    if role == UserRole.ADMIN:
        fin_client = APIClient()
        fin_client.force_authenticate(user=finance_7b_setup["finance_user"])
        inv_id = fin_client.post(
            "/api/v1/finance/invoices/",
            {"sales_order_id": str(so_dispatched.id)},
            format="json",
            HTTP_IDEMPOTENCY_KEY="idor-seed-inv",
        ).json()["id"]
        pay_id = fin_client.post(
            "/api/v1/finance/payments/",
            {"invoice_id": inv_id, "amount": "50.00"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="idor-seed-pay",
        ).json()["id"]
        assert (
            fin_client.get(f"/api/v1/finance/invoices/?status={InvoiceStatus.PARTIALLY_PAID}")
            .status_code
            == 200
        )
        assert fin_client.get(f"/api/v1/finance/payments/?invoice_id={inv_id}").status_code == 200

        other_fin = User.objects.create_user(
            username="other_7b_fin",
            email="other_7b@other-co.test",
            full_name="Other 7B Finance",
            password=STRONG_PASSWORD,
            role=UserRole.FINANCE,
            company_code="OTHER_CO",
        )
        other_client = APIClient()
        other_client.force_authenticate(user=other_fin)
        assert other_client.get(f"/api/v1/finance/invoices/{inv_id}/").status_code == 404
        assert other_client.get(f"/api/v1/finance/payments/{pay_id}/").status_code == 404
        assert other_client.post(f"/api/v1/finance/invoices/{inv_id}/void/").status_code == 404
