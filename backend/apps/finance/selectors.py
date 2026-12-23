"""Read-only query helpers and financial reports for finance."""
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Q, QuerySet, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.finance.models import (
    Account,
    AccountCode,
    AccountingPeriod,
    CustomerPayment,
    Invoice,
    InvoiceStatus,
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    NormalBalance,
)
from apps.inventory.selectors import get_inventory_valuation_totals, list_stock_balances

MONEY_QUANTUM = Decimal("0.01")


def _round_money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def list_accounts(*, company_code: str, account_type: str | None = None) -> QuerySet[Account]:
    """Return Chart of Accounts entries scoped to caller's company."""
    qs = Account.objects.filter(company_code=company_code).order_by("code")
    if account_type:
        qs = qs.filter(account_type=account_type)
    return qs


def list_accounting_periods(
    *, company_code: str, status: str | None = None
) -> QuerySet[AccountingPeriod]:
    """Return accounting periods scoped to caller's company."""
    qs = (
        AccountingPeriod.objects.select_related("closed_by", "reopened_by")
        .filter(company_code=company_code)
        .order_by("-start_date", "name")
    )
    if status:
        qs = qs.filter(status=status)
    return qs


def list_journal_entries(
    *,
    company_code: str,
    status: str | None = None,
    source_type: str | None = None,
    event: str | None = None,
    period_id=None,
) -> QuerySet[JournalEntry]:
    """Return journal entries with preloaded lines scoped to caller's company."""
    qs = (
        JournalEntry.objects.select_related("period", "created_by", "posted_by", "reversed_entry")
        .prefetch_related("lines__account")
        .filter(company_code=company_code)
        .order_by("-entry_date", "-created_at")
    )
    if status:
        qs = qs.filter(status=status)
    if source_type:
        qs = qs.filter(source_type=source_type)
    if event:
        qs = qs.filter(event=event)
    if period_id:
        qs = qs.filter(period_id=period_id)
    return qs


def list_invoices(
    *,
    company_code: str,
    status: str | None = None,
    customer_id=None,
    search: str | None = None,
) -> QuerySet[Invoice]:
    """Return customer invoices scoped to caller's company."""
    qs = (
        Invoice.objects.select_related(
            "sales_order", "customer", "journal_entry", "void_journal_entry", "created_by"
        )
        .prefetch_related("lines__product")
        .filter(company_code=company_code)
        .order_by("-issue_date", "-created_at")
    )
    if status:
        qs = qs.filter(status=status)
    if customer_id:
        qs = qs.filter(customer_id=customer_id)
    term = (search or "").strip()
    if term:
        qs = qs.filter(Q(invoice_number__icontains=term) | Q(customer__name__icontains=term))
    return qs


def list_customer_payments(
    *,
    company_code: str,
    invoice_id=None,
    customer_id=None,
) -> QuerySet[CustomerPayment]:
    """Return customer payments scoped to caller's company."""
    qs = (
        CustomerPayment.objects.select_related("invoice", "customer", "journal_entry", "created_by")
        .filter(company_code=company_code)
        .order_by("-payment_date", "-created_at")
    )
    if invoice_id:
        qs = qs.filter(invoice_id=invoice_id)
    if customer_id:
        qs = qs.filter(customer_id=customer_id)
    return qs


def get_trial_balance(*, company_code: str, period_id=None, as_of_date=None) -> dict:
    """Compute posted trial balance across all GL accounts for a company."""
    accounts = list(list_accounts(company_code=company_code))
    line_qs = JournalLine.objects.filter(
        entry__company_code=company_code,
        entry__status=JournalEntryStatus.POSTED,
    )
    if period_id:
        line_qs = line_qs.filter(entry__period_id=period_id)
    if as_of_date:
        line_qs = line_qs.filter(entry__entry_date__lte=as_of_date)

    sums_by_account = {
        row["account_id"]: row
        for row in line_qs.values("account_id").annotate(
            total_debit=Coalesce(Sum("debit"), Decimal("0.00")),
            total_credit=Coalesce(Sum("credit"), Decimal("0.00")),
        )
    }

    rows = []
    grand_debit = Decimal("0.00")
    grand_credit = Decimal("0.00")
    for acc in accounts:
        agg = sums_by_account.get(acc.id)
        dr = _round_money(agg["total_debit"]) if agg else Decimal("0.00")
        cr = _round_money(agg["total_credit"]) if agg else Decimal("0.00")
        grand_debit = _round_money(grand_debit + dr)
        grand_credit = _round_money(grand_credit + cr)
        net = (
            _round_money(dr - cr)
            if acc.normal_balance == NormalBalance.DEBIT
            else _round_money(cr - dr)
        )
        rows.append(
            {
                "account_id": str(acc.id),
                "code": acc.code,
                "name": acc.name,
                "account_type": acc.account_type,
                "normal_balance": acc.normal_balance,
                "total_debit": dr,
                "total_credit": cr,
                "net_balance": net,
            }
        )

    return {
        "accounts": rows,
        "grand_total_debit": grand_debit,
        "grand_total_credit": grand_credit,
        "is_balanced": grand_debit == grand_credit,
    }


def get_account_ledger(
    *,
    company_code: str,
    account: Account,
    start_date=None,
    end_date=None,
) -> dict:
    """Return chronological posted lines and running balance for a single GL account."""
    qs = (
        JournalLine.objects.select_related("entry")
        .filter(
            entry__company_code=company_code,
            entry__status=JournalEntryStatus.POSTED,
            account=account,
        )
        .order_by("entry__entry_date", "entry__created_at", "line_number")
    )
    if start_date:
        qs = qs.filter(entry__entry_date__gte=start_date)
    if end_date:
        qs = qs.filter(entry__entry_date__lte=end_date)

    running = Decimal("0.00")
    movements = []
    for ln in qs:
        delta = (
            ln.debit - ln.credit
            if account.normal_balance == NormalBalance.DEBIT
            else ln.credit - ln.debit
        )
        running = _round_money(running + delta)
        movements.append(
            {
                "entry_id": str(ln.entry_id),
                "entry_number": ln.entry.entry_number,
                "entry_date": str(ln.entry.entry_date),
                "source_type": ln.entry.source_type,
                "event": ln.entry.event,
                "description": ln.description or ln.entry.description,
                "debit": ln.debit,
                "credit": ln.credit,
                "running_balance": running,
            }
        )

    return {
        "account_id": str(account.id),
        "account_code": account.code,
        "account_name": account.name,
        "normal_balance": account.normal_balance,
        "closing_balance": running,
        "movements": movements,
    }


def get_ar_aging(*, company_code: str, as_of_date=None) -> dict:
    """Compute Accounts Receivable aging buckets over open invoices."""
    ref_date = as_of_date or timezone.localdate()
    open_invoices = list_invoices(company_code=company_code).filter(
        status__in=[InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID]
    )

    buckets = {
        "current": Decimal("0.00"),
        "days_1_30": Decimal("0.00"),
        "days_31_60": Decimal("0.00"),
        "days_61_90": Decimal("0.00"),
        "days_over_90": Decimal("0.00"),
    }
    invoice_rows = []
    total_ar = Decimal("0.00")

    for inv in open_invoices:
        due_bal = _round_money(inv.balance_due)
        if due_bal <= Decimal("0.00"):
            continue
        days_past_due = (ref_date - inv.due_date).days
        if days_past_due <= 0:
            bucket = "current"
        elif days_past_due <= 30:
            bucket = "days_1_30"
        elif days_past_due <= 60:
            bucket = "days_31_60"
        elif days_past_due <= 90:
            bucket = "days_61_90"
        else:
            bucket = "days_over_90"

        buckets[bucket] = _round_money(buckets[bucket] + due_bal)
        total_ar = _round_money(total_ar + due_bal)
        invoice_rows.append(
            {
                "invoice_id": str(inv.id),
                "invoice_number": inv.invoice_number,
                "customer_code": inv.customer.code,
                "customer_name": inv.customer.name,
                "issue_date": str(inv.issue_date),
                "due_date": str(inv.due_date),
                "total_amount": inv.total_amount,
                "amount_paid": inv.amount_paid,
                "balance_due": due_bal,
                "days_past_due": max(0, days_past_due),
                "bucket": bucket,
            }
        )

    return {
        "as_of_date": str(ref_date),
        "total_ar": total_ar,
        "buckets": buckets,
        "invoices": invoice_rows,
    }


def get_inventory_valuation_report(*, company_code: str) -> dict:
    """Return sub-ledger stock valuation lines and tie-out against inventory GL accounts."""
    balances = list(list_stock_balances(company_code=company_code))
    items = [
        {
            "product_id": str(b.product_id),
            "sku": b.product.sku,
            "product_name": b.product.name,
            "product_type": b.product.product_type,
            "warehouse_id": str(b.warehouse_id),
            "warehouse_code": b.warehouse.code,
            "quantity_on_hand": b.quantity_on_hand,
            "average_unit_cost": b.average_unit_cost,
            "inventory_value": b.inventory_value,
        }
        for b in balances
    ]
    subledger = get_inventory_valuation_totals(company_code=company_code)

    posted_lines = JournalLine.objects.filter(
        entry__company_code=company_code,
        entry__status=JournalEntryStatus.POSTED,
        account__code__in=[
            AccountCode.RAW_MATERIAL_INVENTORY,
            AccountCode.FINISHED_GOODS_INVENTORY,
        ],
    ).values("account__code").annotate(
        total_debit=Coalesce(Sum("debit"), Decimal("0.00")),
        total_credit=Coalesce(Sum("credit"), Decimal("0.00")),
    )
    gl_by_code = {
        row["account__code"]: _round_money(row["total_debit"] - row["total_credit"])
        for row in posted_lines
    }
    gl_raw = gl_by_code.get(AccountCode.RAW_MATERIAL_INVENTORY, Decimal("0.00"))
    gl_fg = gl_by_code.get(AccountCode.FINISHED_GOODS_INVENTORY, Decimal("0.00"))
    gl_total = _round_money(gl_raw + gl_fg)

    return {
        "items": items,
        "subledger_raw_value": subledger["raw_value"],
        "subledger_finished_goods_value": subledger["finished_goods_value"],
        "subledger_total_value": subledger["total_value"],
        "gl_raw_inventory_balance": gl_raw,
        "gl_finished_goods_inventory_balance": gl_fg,
        "gl_total_inventory_balance": gl_total,
        "variance": _round_money(subledger["total_value"] - gl_total),
        "is_reconciled": (
            subledger["raw_value"] == gl_raw
            and subledger["finished_goods_value"] == gl_fg
            and subledger["total_value"] == gl_total
            and subledger["total_value"] == subledger["ledger_tx_total_value"]
        ),
    }
