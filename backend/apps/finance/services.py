"""Transactional double-entry accounting services, CoA seeding, periods, and auto-postings."""
import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import uuid

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.http import HttpRequest
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.audit.services import record_audit_event
from apps.finance.models import (
    Account,
    AccountCode,
    AccountingPeriod,
    AccountingPeriodStatus,
    AccountType,
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    NormalBalance,
)
from apps.inventory.models import ProductType
from apps.inventory.selectors import get_inventory_valuation_totals

MONEY_QUANTUM = Decimal("0.01")

DEFAULT_CHART_OF_ACCOUNTS: tuple[dict, ...] = (
    {
        "code": AccountCode.CASH,
        "name": "Cash",
        "account_type": AccountType.ASSET,
        "normal_balance": NormalBalance.DEBIT,
    },
    {
        "code": AccountCode.ACCOUNTS_RECEIVABLE,
        "name": "Accounts Receivable",
        "account_type": AccountType.ASSET,
        "normal_balance": NormalBalance.DEBIT,
    },
    {
        "code": AccountCode.RAW_MATERIAL_INVENTORY,
        "name": "Raw Material Inventory",
        "account_type": AccountType.ASSET,
        "normal_balance": NormalBalance.DEBIT,
    },
    {
        "code": AccountCode.FINISHED_GOODS_INVENTORY,
        "name": "Finished Goods Inventory",
        "account_type": AccountType.ASSET,
        "normal_balance": NormalBalance.DEBIT,
    },
    {
        "code": AccountCode.GRNI,
        "name": "Goods Received Not Invoiced",
        "account_type": AccountType.LIABILITY,
        "normal_balance": NormalBalance.CREDIT,
    },
    {
        "code": AccountCode.SALES_TAX_PAYABLE,
        "name": "Sales Tax Payable",
        "account_type": AccountType.LIABILITY,
        "normal_balance": NormalBalance.CREDIT,
    },
    {
        "code": AccountCode.OPENING_BALANCE_EQUITY,
        "name": "Opening Balance Equity",
        "account_type": AccountType.EQUITY,
        "normal_balance": NormalBalance.CREDIT,
    },
    {
        "code": AccountCode.REVENUE,
        "name": "Revenue",
        "account_type": AccountType.REVENUE,
        "normal_balance": NormalBalance.CREDIT,
    },
    {
        "code": AccountCode.COGS,
        "name": "Cost of Goods Sold",
        "account_type": AccountType.EXPENSE,
        "normal_balance": NormalBalance.DEBIT,
    },
    {
        "code": AccountCode.INVENTORY_ADJUSTMENT,
        "name": "Inventory Adjustment",
        "account_type": AccountType.EXPENSE,
        "normal_balance": NormalBalance.DEBIT,
    },
)


class AccountingPostingError(APIException):
    """Raised when a GL posting violates balance, account, or immutability invariants."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Accounting posting error."
    default_code = "accounting_posting_error"


class ClosedAccountingPeriodError(APIException):
    """Raised when posting is attempted into a closed or non-existent period."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Accounting period is closed."
    default_code = "closed_accounting_period"


class DuplicatePostingError(APIException):
    """Raised when a duplicate automatic posting or duplicate reversal is attempted."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Duplicate accounting posting."
    default_code = "duplicate_posting"


class InvalidPeriodTransitionError(APIException):
    """Raised on invalid accounting period state transition or overlap."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Invalid accounting period transition."
    default_code = "invalid_period_transition"


def _round_money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def _build_entry_number() -> str:
    return f"JE-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def ensure_default_chart_of_accounts(*, company_code: str) -> dict[str, Account]:
    """Idempotently seed the 8 standard Chart of Accounts rows for a company."""
    accounts_by_code = {
        acc.code: acc for acc in Account.objects.filter(company_code=company_code)
    }
    for spec in DEFAULT_CHART_OF_ACCOUNTS:
        if spec["code"] not in accounts_by_code:
            try:
                with transaction.atomic():
                    acc, _ = Account.objects.get_or_create(
                        company_code=company_code,
                        code=spec["code"],
                        defaults={
                            "name": spec["name"],
                            "account_type": spec["account_type"],
                            "normal_balance": spec["normal_balance"],
                        },
                    )
                    accounts_by_code[acc.code] = acc
            except IntegrityError:
                accounts_by_code[spec["code"]] = Account.objects.get(
                    company_code=company_code, code=spec["code"]
                )
    return accounts_by_code


def _resolve_open_period_for_posting(*, company_code: str, entry_date: date) -> AccountingPeriod:
    """Resolve and lock the open AccountingPeriod covering entry_date.

    If zero periods exist for the company yet (e.g., fresh unit test DB), lazily creates
    an OPEN period for entry_date's calendar month. If periods exist and either none covers
    entry_date or the matching period is CLOSED, raises ClosedAccountingPeriodError.
    """
    period = (
        AccountingPeriod.objects.select_for_update()
        .filter(
            company_code=company_code,
            start_date__lte=entry_date,
            end_date__gte=entry_date,
        )
        .first()
    )
    if period is not None:
        if period.status != AccountingPeriodStatus.OPEN:
            raise ClosedAccountingPeriodError(
                f"Accounting period '{period.name}' is closed for {entry_date}."
            )
        return period

    if AccountingPeriod.objects.filter(company_code=company_code).exists():
        raise ClosedAccountingPeriodError(
            f"No open accounting period covers posting date {entry_date}."
        )

    last_day = calendar.monthrange(entry_date.year, entry_date.month)[1]
    start_of_month = date(entry_date.year, entry_date.month, 1)
    end_of_month = date(entry_date.year, entry_date.month, last_day)
    name = f"{entry_date.year:04d}-{entry_date.month:02d}"
    try:
        with transaction.atomic():
            created, _ = AccountingPeriod.objects.get_or_create(
                company_code=company_code,
                name=name,
                defaults={
                    "start_date": start_of_month,
                    "end_date": end_of_month,
                    "status": AccountingPeriodStatus.OPEN,
                },
            )
    except IntegrityError:
        created = AccountingPeriod.objects.get(company_code=company_code, name=name)

    locked = AccountingPeriod.objects.select_for_update().get(pk=created.pk)
    if locked.status != AccountingPeriodStatus.OPEN:
        raise ClosedAccountingPeriodError(
            f"Accounting period '{locked.name}' is closed for {entry_date}."
        )
    return locked


def create_accounting_period(
    *,
    actor,
    name: str,
    start_date: date,
    end_date: date,
    request: HttpRequest | None = None,
) -> AccountingPeriod:
    """Create a new open accounting period ensuring non-overlapping dates per company."""
    if end_date < start_date:
        raise InvalidPeriodTransitionError("Period end_date must be >= start_date.")
    cleaned_name = name.strip()
    if not cleaned_name:
        raise InvalidPeriodTransitionError("Period name is required.")

    with transaction.atomic():
        overlapping = AccountingPeriod.objects.select_for_update().filter(
            company_code=actor.company_code,
            start_date__lte=end_date,
            end_date__gte=start_date,
        )
        if overlapping.exists():
            raise InvalidPeriodTransitionError(
                "Accounting period dates overlap with an existing period."
            )
        try:
            period = AccountingPeriod.objects.create(
                company_code=actor.company_code,
                name=cleaned_name,
                start_date=start_date,
                end_date=end_date,
                status=AccountingPeriodStatus.OPEN,
            )
        except IntegrityError as exc:
            raise InvalidPeriodTransitionError(
                f"Accounting period '{cleaned_name}' already exists."
            ) from exc

        record_audit_event(
            action="finance.period_created",
            target_type="finance.AccountingPeriod",
            target_id=str(period.id),
            actor=actor,
            after_values={
                "name": period.name,
                "start_date": str(period.start_date),
                "end_date": str(period.end_date),
                "status": period.status,
            },
            request=request,
            company_code=actor.company_code,
        )
        return period


def close_accounting_period(
    *,
    actor,
    period: AccountingPeriod,
    request: HttpRequest | None = None,
) -> AccountingPeriod:
    """Close an OPEN accounting period and record an audit entry."""
    with transaction.atomic():
        locked = AccountingPeriod.objects.select_for_update().get(pk=period.pk)
        if locked.status != AccountingPeriodStatus.OPEN:
            raise InvalidPeriodTransitionError(
                f"Cannot close accounting period '{locked.name}' in status '{locked.status}'."
            )
        before_status = locked.status
        locked.status = AccountingPeriodStatus.CLOSED
        locked.closed_by = actor
        locked.closed_at = timezone.now()
        locked.save(update_fields=["status", "closed_by", "closed_at", "updated_at"])

        record_audit_event(
            action="finance.period_closed",
            target_type="finance.AccountingPeriod",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={"status": locked.status, "name": locked.name},
            request=request,
            company_code=actor.company_code,
        )
        return locked


def reopen_accounting_period(
    *,
    actor,
    period: AccountingPeriod,
    request: HttpRequest | None = None,
) -> AccountingPeriod:
    """Reopen a CLOSED accounting period and record an audit entry."""
    with transaction.atomic():
        locked = AccountingPeriod.objects.select_for_update().get(pk=period.pk)
        if locked.status != AccountingPeriodStatus.CLOSED:
            raise InvalidPeriodTransitionError(
                f"Cannot reopen accounting period '{locked.name}' in status '{locked.status}'."
            )
        before_status = locked.status
        locked.status = AccountingPeriodStatus.OPEN
        locked.reopened_by = actor
        locked.reopened_at = timezone.now()
        locked.save(update_fields=["status", "reopened_by", "reopened_at", "updated_at"])

        record_audit_event(
            action="finance.period_reopened",
            target_type="finance.AccountingPeriod",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={"status": locked.status, "name": locked.name},
            request=request,
            company_code=actor.company_code,
        )
        return locked


def _validate_and_build_lines(
    *,
    company_code: str,
    lines_spec: list[dict],
) -> list[dict]:
    if len(lines_spec) < 2:
        raise AccountingPostingError("A journal entry must contain at least 2 lines.")

    accounts_by_code = ensure_default_chart_of_accounts(company_code=company_code)
    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")
    normalized: list[dict] = []

    for idx, line in enumerate(lines_spec, start=1):
        account = line.get("account")
        if account is None:
            account_code = line.get("account_code")
            account = accounts_by_code.get(account_code)
        if account is None or account.company_code != company_code or not account.is_active:
            raise AccountingPostingError("Target GL account is missing or inactive.")

        debit = _round_money(line.get("debit", Decimal("0.00")))
        credit = _round_money(line.get("credit", Decimal("0.00")))
        if debit < Decimal("0.00") or credit < Decimal("0.00"):
            raise AccountingPostingError("Journal line debit and credit must be non-negative.")
        if (debit > Decimal("0.00") and credit > Decimal("0.00")) or (
            debit == Decimal("0.00") and credit == Decimal("0.00")
        ):
            raise AccountingPostingError(
                "Each journal line must have either a positive debit or a positive credit."
            )

        total_debit += debit
        total_credit += credit
        normalized.append(
            {
                "line_number": idx,
                "account": account,
                "debit": debit,
                "credit": credit,
                "description": (line.get("description") or "").strip()[:255],
            }
        )

    if total_debit <= Decimal("0.00") or total_debit != total_credit:
        raise AccountingPostingError(
            f"Unbalanced journal entry: debit={total_debit} != credit={total_credit}."
        )
    return normalized


def post_automatic_journal_entry(
    *,
    actor,
    source_type: str,
    source_id: str,
    event: str,
    description: str,
    lines: list[dict],
    entry_date: date | None = None,
    reversed_entry: JournalEntry | None = None,
    request: HttpRequest | None = None,
) -> tuple[JournalEntry, bool]:
    """Post a balanced, immutable automatic journal entry idempotently inside transaction.atomic().

    Returns (entry, created). Raises ClosedAccountingPeriodError or AccountingPostingError
    if the period is closed or lines do not balance.
    """
    if not source_type or not source_id or not event:
        raise AccountingPostingError("source_type, source_id, and event are required.")

    effective_date = entry_date or timezone.localdate()
    currency = getattr(settings, "ERP_BASE_CURRENCY", "USD")

    with transaction.atomic():
        period = _resolve_open_period_for_posting(
            company_code=actor.company_code,
            entry_date=effective_date,
        )
        normalized_lines = _validate_and_build_lines(
            company_code=actor.company_code,
            lines_spec=lines,
        )

        try:
            with transaction.atomic():
                entry = JournalEntry.objects.create(
                    company_code=actor.company_code,
                    entry_number=_build_entry_number(),
                    entry_date=effective_date,
                    period=period,
                    status=JournalEntryStatus.DRAFT,
                    is_manual=False,
                    source_type=source_type,
                    source_id=str(source_id),
                    event=event,
                    description=description.strip()[:255],
                    currency=currency,
                    reversed_entry=reversed_entry,
                    created_by=actor,
                    posted_by=actor,
                    posted_at=timezone.now(),
                )
        except IntegrityError:
            existing = JournalEntry.objects.prefetch_related("lines__account").filter(
                company_code=actor.company_code,
                source_type=source_type,
                source_id=str(source_id),
                event=event,
            ).first()
            if existing is not None:
                return existing, False
            raise

        JournalLine.objects.bulk_create(
            [
                JournalLine(
                    entry=entry,
                    line_number=item["line_number"],
                    account=item["account"],
                    debit=item["debit"],
                    credit=item["credit"],
                    description=item["description"],
                )
                for item in normalized_lines
            ]
        )
        entry.status = JournalEntryStatus.POSTED
        entry.save(update_fields=["status"])

        record_audit_event(
            action="finance.journal_posted",
            target_type="finance.JournalEntry",
            target_id=str(entry.id),
            actor=actor,
            after_values={
                "entry_number": entry.entry_number,
                "source_type": source_type,
                "source_id": str(source_id),
                "event": event,
                "period": period.name,
            },
            request=request,
            company_code=actor.company_code,
        )
        return entry, True


def reverse_journal_entry(
    *,
    actor,
    entry: JournalEntry,
    reason: str = "",
    entry_date: date | None = None,
    request: HttpRequest | None = None,
) -> JournalEntry:
    """Create a posted reversal entry with swapped debits and credits; original stays immutable."""
    with transaction.atomic():
        locked = (
            JournalEntry.objects.select_for_update()
            .prefetch_related("lines__account")
            .get(pk=entry.pk)
        )
        if locked.status != JournalEntryStatus.POSTED:
            raise AccountingPostingError("Only posted journal entries can be reversed.")
        if JournalEntry.objects.filter(reversed_entry=locked).exists():
            raise DuplicatePostingError(
                f"Journal entry '{locked.entry_number}' has already been reversed."
            )

        swapped_lines = [
            {
                "account": line.account,
                "debit": line.credit,
                "credit": line.debit,
                "description": f"Reversal of {locked.entry_number}: {line.description}".strip(),
            }
            for line in locked.lines.all()
        ]
        note = reason.strip()
        desc = (
            f"Reversal of {locked.entry_number}"
            + (f" ({note})" if note else "")
        )
        reversal, _ = post_automatic_journal_entry(
            actor=actor,
            source_type="finance.JournalEntry",
            source_id=str(locked.id),
            event="reversal",
            description=desc,
            lines=swapped_lines,
            entry_date=entry_date,
            reversed_entry=locked,
            request=request,
        )
        record_audit_event(
            action="finance.journal_reversed",
            target_type="finance.JournalEntry",
            target_id=str(locked.id),
            actor=actor,
            after_values={
                "reversed_entry_number": locked.entry_number,
                "reversal_entry_number": reversal.entry_number,
                "reason": note,
            },
            request=request,
            company_code=actor.company_code,
        )
        return reversal


def _inventory_account_code_for_product_type(product_type: str) -> str:
    if product_type == ProductType.FINISHED_GOOD:
        return AccountCode.FINISHED_GOODS_INVENTORY
    return AccountCode.RAW_MATERIAL_INVENTORY


def post_goods_receipt_journal(
    *,
    actor,
    receipt_id,
    receipt_number: str,
    amount: Decimal,
    request: HttpRequest | None = None,
) -> JournalEntry | None:
    """Post Goods Receipt GL entry: debit Raw Material Inventory (1200), credit GRNI (2000)."""
    rounded = _round_money(amount)
    with transaction.atomic():
        effective_date = timezone.localdate()
        _resolve_open_period_for_posting(
            company_code=actor.company_code,
            entry_date=effective_date,
        )
        if rounded <= Decimal("0.00"):
            return None
        entry, _ = post_automatic_journal_entry(
            actor=actor,
            source_type="procurement.GoodsReceipt",
            source_id=str(receipt_id),
            event="goods_receipt",
            description=f"Goods Receipt {receipt_number}",
            entry_date=effective_date,
            lines=[
                {
                    "account_code": AccountCode.RAW_MATERIAL_INVENTORY,
                    "debit": rounded,
                    "credit": Decimal("0.00"),
                    "description": f"Raw material receipt {receipt_number}",
                },
                {
                    "account_code": AccountCode.GRNI,
                    "debit": Decimal("0.00"),
                    "credit": rounded,
                    "description": f"GRNI accrual {receipt_number}",
                },
            ],
            request=request,
        )
        return entry


def post_production_journal(
    *,
    actor,
    production_record_id,
    work_order_number: str,
    amount: Decimal,
    request: HttpRequest | None = None,
) -> JournalEntry | None:
    """Post Production GL entry: debit Finished Goods (1210), credit Raw Inventory (1200)."""
    rounded = _round_money(amount)
    with transaction.atomic():
        effective_date = timezone.localdate()
        _resolve_open_period_for_posting(
            company_code=actor.company_code,
            entry_date=effective_date,
        )
        if rounded <= Decimal("0.00"):
            return None
        entry, _ = post_automatic_journal_entry(
            actor=actor,
            source_type="manufacturing.ProductionRecord",
            source_id=str(production_record_id),
            event="production_receipt",
            description=f"Production receipt for {work_order_number}",
            entry_date=effective_date,
            lines=[
                {
                    "account_code": AccountCode.FINISHED_GOODS_INVENTORY,
                    "debit": rounded,
                    "credit": Decimal("0.00"),
                    "description": f"Finished goods produced ({work_order_number})",
                },
                {
                    "account_code": AccountCode.RAW_MATERIAL_INVENTORY,
                    "debit": Decimal("0.00"),
                    "credit": rounded,
                    "description": f"Raw material consumed ({work_order_number})",
                },
            ],
            request=request,
        )
        return entry


def post_sales_dispatch_journal(
    *,
    actor,
    order_id,
    order_number: str,
    dispatched_items: list[tuple[str, Decimal]],
    request: HttpRequest | None = None,
) -> JournalEntry | None:
    """Post Sales Dispatch GL entry: debit COGS (5000), credit Inventory (1210/1200)."""
    with transaction.atomic():
        effective_date = timezone.localdate()
        _resolve_open_period_for_posting(
            company_code=actor.company_code,
            entry_date=effective_date,
        )

        credits_by_account: dict[str, Decimal] = {}
        total_cogs = Decimal("0.00")
        for product_type, cost_amount in dispatched_items:
            rounded = _round_money(cost_amount)
            if rounded <= Decimal("0.00"):
                continue
            acct_code = _inventory_account_code_for_product_type(product_type)
            credits_by_account[acct_code] = _round_money(
                credits_by_account.get(acct_code, Decimal("0.00")) + rounded
            )
            total_cogs = _round_money(total_cogs + rounded)

        if total_cogs <= Decimal("0.00"):
            return None

        lines: list[dict] = [
            {
                "account_code": AccountCode.COGS,
                "debit": total_cogs,
                "credit": Decimal("0.00"),
                "description": f"COGS for dispatch {order_number}",
            }
        ]
        for acct_code in sorted(credits_by_account.keys()):
            lines.append(
                {
                    "account_code": acct_code,
                    "debit": Decimal("0.00"),
                    "credit": credits_by_account[acct_code],
                    "description": f"Inventory issued for {order_number}",
                }
            )

        entry, _ = post_automatic_journal_entry(
            actor=actor,
            source_type="sales.SalesOrder",
            source_id=str(order_id),
            event="sales_dispatch",
            description=f"Sales Dispatch {order_number}",
            entry_date=effective_date,
            lines=lines,
            request=request,
        )
        return entry


def post_inventory_receipt_journal(
    *,
    actor,
    tx_id,
    sku: str,
    warehouse_code: str,
    product_type: str,
    amount: Decimal,
    notes: str = "",
    request: HttpRequest | None = None,
) -> JournalEntry | None:
    """Post direct/opening receipt: DR Inventory (1200/1210), CR Opening Balance Equity (3000)."""
    rounded = _round_money(amount)
    with transaction.atomic():
        effective_date = timezone.localdate()
        _resolve_open_period_for_posting(
            company_code=actor.company_code,
            entry_date=effective_date,
        )
        if rounded <= Decimal("0.00"):
            return None
        inv_account = _inventory_account_code_for_product_type(product_type)
        detail = f"{sku}@{warehouse_code}" + (f" ({notes})" if notes else "")
        entry, _ = post_automatic_journal_entry(
            actor=actor,
            source_type="inventory.InventoryTransaction",
            source_id=str(tx_id),
            event="manual_receipt",
            description=f"Inventory opening/manual receipt: {detail}"[:255],
            entry_date=effective_date,
            lines=[
                {
                    "account_code": inv_account,
                    "debit": rounded,
                    "credit": Decimal("0.00"),
                    "description": f"Inventory receipt {sku}@{warehouse_code}",
                },
                {
                    "account_code": AccountCode.OPENING_BALANCE_EQUITY,
                    "debit": Decimal("0.00"),
                    "credit": rounded,
                    "description": f"Opening balance equity offset {sku}@{warehouse_code}",
                },
            ],
            request=request,
        )
        return entry


def post_inventory_adjustment_journal(
    *,
    actor,
    tx_id,
    sku: str,
    warehouse_code: str,
    product_type: str,
    quantity_delta: Decimal,
    amount: Decimal,
    notes: str = "",
    request: HttpRequest | None = None,
) -> JournalEntry | None:
    """Post inventory adjustment/issue: +delta DR Inv / CR 5100; -delta DR 5100 / CR Inv."""
    rounded = _round_money(amount)
    with transaction.atomic():
        effective_date = timezone.localdate()
        _resolve_open_period_for_posting(
            company_code=actor.company_code,
            entry_date=effective_date,
        )
        if rounded <= Decimal("0.00"):
            return None
        inv_account = _inventory_account_code_for_product_type(product_type)
        if quantity_delta > Decimal("0"):
            lines = [
                {
                    "account_code": inv_account,
                    "debit": rounded,
                    "credit": Decimal("0.00"),
                    "description": f"Positive inventory adjustment {sku}@{warehouse_code}",
                },
                {
                    "account_code": AccountCode.INVENTORY_ADJUSTMENT,
                    "debit": Decimal("0.00"),
                    "credit": rounded,
                    "description": f"Inventory adjustment offset {sku}@{warehouse_code}",
                },
            ]
        else:
            lines = [
                {
                    "account_code": AccountCode.INVENTORY_ADJUSTMENT,
                    "debit": rounded,
                    "credit": Decimal("0.00"),
                    "description": f"Negative inventory adjustment {sku}@{warehouse_code}",
                },
                {
                    "account_code": inv_account,
                    "debit": Decimal("0.00"),
                    "credit": rounded,
                    "description": f"Inventory reduction {sku}@{warehouse_code}",
                },
            ]
        entry, _ = post_automatic_journal_entry(
            actor=actor,
            source_type="inventory.InventoryTransaction",
            source_id=str(tx_id),
            event="stock_adjustment",
            description=f"Inventory adjustment {sku}@{warehouse_code}: {notes}".strip()[:255],
            entry_date=effective_date,
            lines=lines,
            request=request,
        )
        return entry


def reconcile_inventory_subledger_to_gl(*, company_code: str) -> dict:
    """Compare StockBalance & InventoryTransaction sub-ledger value against GL inventory."""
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
        "subledger_raw_value": subledger["raw_value"],
        "subledger_finished_goods_value": subledger["finished_goods_value"],
        "subledger_total_value": subledger["total_value"],
        "ledger_tx_total_value": subledger["ledger_tx_total_value"],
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
