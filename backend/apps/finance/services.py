"""Transactional double-entry accounting services, invoicing, payments, and auto-postings."""
import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import uuid

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.http import HttpRequest
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.renderers import JSONRenderer

from apps.audit.services import record_audit_event
from apps.finance.models import (
    Account,
    AccountCode,
    AccountingPeriod,
    AccountingPeriodStatus,
    AccountType,
    CompanySequence,
    CustomerPayment,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    JournalEntry,
    JournalEntryStatus,
    JournalLine,
    NormalBalance,
)
from apps.finance.serializers import (
    CustomerPaymentSerializer,
    InvoiceSerializer,
)
from apps.inventory.models import ProductType
from apps.inventory.selectors import get_inventory_valuation_totals
from apps.sales.models import SalesOrderStatus
from apps.sales.selectors import list_sales_orders_for_company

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


class DuplicateInvoiceError(APIException):
    """Raised when attempting to invoice an already-invoiced sales order."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "An invoice already exists for this sales order."
    default_code = "duplicate_invoice"


class InvoiceConflictError(APIException):
    """Raised when an invoice Idempotency-Key is reused with a different payload."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Idempotency-Key was already used with a different invoice payload."
    default_code = "invoice_idempotency_conflict"


class InvalidInvoiceOperationError(APIException):
    """Raised on invalid invoice inputs or state transitions."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Invalid invoice operation."
    default_code = "invalid_invoice_operation"


class OverPaymentError(APIException):
    """Raised when a payment exceeds an invoice's remaining balance due."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Payment amount exceeds invoice balance due."
    default_code = "overpayment_not_allowed"


class PaymentConflictError(APIException):
    """Raised when a payment Idempotency-Key is reused with a different payload."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Idempotency-Key was already used with a different payment payload."
    default_code = "payment_idempotency_conflict"


class InvalidJournalTransitionError(APIException):
    """Raised on invalid manual journal status transition."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Invalid journal entry transition."
    default_code = "invalid_journal_transition"


class SeparationOfDutiesError(APIException):
    """Raised when a manual journal creator tries to post their own entry."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Separation of duties violation: creator cannot post their own journal."
    default_code = "finance_separation_of_duties"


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
    accounts_by_id = {acc.id: acc for acc in accounts_by_code.values()}
    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")
    normalized: list[dict] = []

    for idx, line in enumerate(lines_spec, start=1):
        account = line.get("account")
        if account is None and line.get("account_id"):
            account = accounts_by_id.get(line["account_id"])
        if account is None and line.get("account_code"):
            account = accounts_by_code.get(line["account_code"])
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


def _next_company_sequence(*, company_code: str, sequence_name: str, prefix: str) -> str:
    """Allocate a gap-free sequential document number using a row-locked counter."""
    try:
        with transaction.atomic():
            CompanySequence.objects.get_or_create(
                company_code=company_code,
                sequence_name=sequence_name,
                defaults={"next_number": 1},
            )
    except IntegrityError:
        pass

    seq = CompanySequence.objects.select_for_update().get(
        company_code=company_code,
        sequence_name=sequence_name,
    )
    current = seq.next_number
    seq.next_number = current + 1
    seq.save(update_fields=["next_number", "updated_at"])
    return f"{prefix}-{timezone.now():%Y}-{current:06d}"


def _hash_payload(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()


def _lock_invoice_for_payment(invoice_id) -> Invoice:
    """Acquire a PostgreSQL FOR UPDATE lock on the target Invoice row."""
    return Invoice.objects.select_for_update().get(pk=invoice_id)


def create_invoice_from_sales_order(
    *,
    actor,
    sales_order_id,
    idempotency_key: str,
    issue_date: date | None = None,
    due_date: date | None = None,
    notes: str = "",
    request: HttpRequest | None = None,
) -> tuple[int, dict, bool]:
    """Create a 1:1 customer invoice from a DISPATCHED SalesOrder and post AR/Revenue/Tax GL."""
    cleaned_key = (idempotency_key or "").strip()
    if not cleaned_key or len(cleaned_key) > 128:
        raise InvalidInvoiceOperationError(
            "Idempotency-Key header is required and must be 1..128 characters."
        )

    effective_issue = issue_date or timezone.localdate()
    effective_due = due_date or (effective_issue + timedelta(days=30))
    if effective_due < effective_issue:
        raise InvalidInvoiceOperationError("due_date must be >= issue_date.")

    req_hash = _hash_payload(
        {
            "sales_order_id": str(sales_order_id),
            "issue_date": str(effective_issue),
            "due_date": str(effective_due),
            "notes": notes.strip(),
        }
    )

    with transaction.atomic():
        existing_by_key = (
            Invoice.objects.select_for_update()
            .filter(company_code=actor.company_code, idempotency_key=cleaned_key)
            .first()
        )
        if existing_by_key is not None:
            if existing_by_key.request_hash != req_hash:
                raise InvoiceConflictError()
            return (
                int(existing_by_key.response_status or status.HTTP_201_CREATED),
                existing_by_key.response_body,
                False,
            )

        locked_order = (
            list_sales_orders_for_company(company_code=actor.company_code)
            .select_for_update()
            .filter(pk=sales_order_id)
            .first()
        )
        if locked_order is None:
            raise InvalidInvoiceOperationError("Sales order not found in company scope.")

        # Re-check idempotency after locking SalesOrder for parallel same-order retries.
        existing_after_lock = (
            Invoice.objects.filter(
                company_code=actor.company_code,
                idempotency_key=cleaned_key,
            ).first()
        )
        if existing_after_lock is not None:
            if existing_after_lock.request_hash != req_hash:
                raise InvoiceConflictError()
            return (
                int(existing_after_lock.response_status or status.HTTP_201_CREATED),
                existing_after_lock.response_body,
                False,
            )

        if locked_order.status != SalesOrderStatus.DISPATCHED:
            raise InvalidInvoiceOperationError(
                f"Cannot invoice sales order in status '{locked_order.status}'; "
                f"order must be '{SalesOrderStatus.DISPATCHED}'."
            )
        if Invoice.objects.filter(sales_order=locked_order).exists():
            raise DuplicateInvoiceError()

        order_lines = list(locked_order.lines.select_related("product").all())
        if not order_lines:
            raise InvalidInvoiceOperationError("Sales order has no lines to invoice.")

        subtotal = _round_money(locked_order.subtotal_amount)
        tax_rate = Decimal(
            getattr(settings, "ERP_DEFAULT_TAX_RATE", Decimal("0.00"))
        ).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        if tax_rate < Decimal("0.0000"):
            raise InvalidInvoiceOperationError("Configured tax rate cannot be negative.")
        tax_amount = _round_money(subtotal * tax_rate)
        total_amount = _round_money(subtotal + tax_amount)
        if total_amount <= Decimal("0.00"):
            raise InvalidInvoiceOperationError("Invoice total_amount must be greater than zero.")

        invoice_number = _next_company_sequence(
            company_code=actor.company_code,
            sequence_name="invoice",
            prefix="INV",
        )

        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    company_code=actor.company_code,
                    invoice_number=invoice_number,
                    sales_order=locked_order,
                    customer=locked_order.customer,
                    status=InvoiceStatus.ISSUED,
                    currency=locked_order.currency,
                    issue_date=effective_issue,
                    due_date=effective_due,
                    tax_rate=tax_rate,
                    subtotal_amount=subtotal,
                    tax_amount=tax_amount,
                    total_amount=total_amount,
                    amount_paid=Decimal("0.00"),
                    idempotency_key=cleaned_key,
                    request_hash=req_hash,
                    notes=notes.strip(),
                    created_by=actor,
                )
        except IntegrityError as exc:
            raise DuplicateInvoiceError() from exc

        InvoiceLine.objects.bulk_create(
            [
                InvoiceLine(
                    invoice=invoice,
                    product=line.product,
                    quantity=line.quantity,
                    unit_price_snapshot=line.unit_price_snapshot,
                    currency=line.currency,
                    line_total=line.line_total,
                )
                for line in order_lines
            ]
        )

        gl_lines = [
            {
                "account_code": AccountCode.ACCOUNTS_RECEIVABLE,
                "debit": total_amount,
                "credit": Decimal("0.00"),
                "description": f"AR for {invoice_number} ({locked_order.order_number})",
            },
            {
                "account_code": AccountCode.REVENUE,
                "debit": Decimal("0.00"),
                "credit": subtotal,
                "description": f"Sales revenue {invoice_number}",
            },
        ]
        if tax_amount > Decimal("0.00"):
            gl_lines.append(
                {
                    "account_code": AccountCode.SALES_TAX_PAYABLE,
                    "debit": Decimal("0.00"),
                    "credit": tax_amount,
                    "description": f"Sales tax payable {invoice_number}",
                }
            )

        je, _ = post_automatic_journal_entry(
            actor=actor,
            source_type="finance.Invoice",
            source_id=str(invoice.id),
            event="invoice_issued",
            description=f"Customer Invoice {invoice_number} for {locked_order.order_number}",
            entry_date=effective_issue,
            lines=gl_lines,
            request=request,
        )
        invoice.journal_entry = je
        invoice.save(update_fields=["journal_entry"])

        fresh_inv = (
            Invoice.objects.select_related("sales_order", "customer", "journal_entry")
            .prefetch_related("lines__product")
            .get(pk=invoice.pk)
        )
        payload = json.loads(
            JSONRenderer().render(InvoiceSerializer(fresh_inv).data).decode("utf-8")
        )
        invoice.response_status = status.HTTP_201_CREATED
        invoice.response_body = payload
        invoice.save(update_fields=["response_status", "response_body"])

        record_audit_event(
            action="finance.invoice_created",
            target_type="finance.Invoice",
            target_id=str(invoice.id),
            actor=actor,
            after_values={
                "invoice_number": invoice.invoice_number,
                "sales_order_number": locked_order.order_number,
                "subtotal_amount": str(subtotal),
                "tax_amount": str(tax_amount),
                "total_amount": str(total_amount),
            },
            request=request,
            company_code=actor.company_code,
        )
        return status.HTTP_201_CREATED, payload, True


def void_invoice(
    *,
    actor,
    invoice: Invoice,
    reason: str = "",
    request: HttpRequest | None = None,
) -> Invoice:
    """Void an unpaid ISSUED invoice by posting a reversal journal entry."""
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk)
        if locked.status != InvoiceStatus.ISSUED or locked.amount_paid > Decimal("0.00"):
            raise InvalidInvoiceOperationError(
                "Only unpaid invoices in status 'issued' can be voided."
            )
        reversal = reverse_journal_entry(
            actor=actor,
            entry=locked.journal_entry,
            reason=reason.strip() or f"Void invoice {locked.invoice_number}",
            request=request,
        )
        before_status = locked.status
        locked.status = InvoiceStatus.VOID
        locked.void_journal_entry = reversal
        locked.voided_by = actor
        locked.voided_at = timezone.now()
        locked.save(
            update_fields=["status", "void_journal_entry", "voided_by", "voided_at", "updated_at"]
        )
        record_audit_event(
            action="finance.invoice_voided",
            target_type="finance.Invoice",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "invoice_number": locked.invoice_number,
                "void_journal_entry_id": str(reversal.id),
                "reason": reason.strip(),
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked


def record_customer_payment(
    *,
    actor,
    invoice: Invoice,
    amount: Decimal,
    idempotency_key: str,
    payment_date: date | None = None,
    reference: str = "",
    notes: str = "",
    request: HttpRequest | None = None,
) -> tuple[int, dict, bool]:
    """Idempotently record partial or full customer payment against an Invoice."""
    cleaned_key = (idempotency_key or "").strip()
    if not cleaned_key or len(cleaned_key) > 128:
        raise InvalidInvoiceOperationError(
            "Idempotency-Key header is required and must be 1..128 characters."
        )

    pay_amount = _round_money(amount)
    if pay_amount <= Decimal("0.00"):
        raise InvalidInvoiceOperationError("Payment amount must be greater than zero.")

    effective_date = payment_date or timezone.localdate()
    req_hash = _hash_payload(
        {
            "invoice_id": str(invoice.id),
            "amount": str(pay_amount),
            "payment_date": str(effective_date),
            "reference": reference.strip(),
            "notes": notes.strip(),
        }
    )

    with transaction.atomic():
        existing_by_key = (
            CustomerPayment.objects.select_for_update()
            .filter(company_code=actor.company_code, idempotency_key=cleaned_key)
            .first()
        )
        if existing_by_key is not None:
            if existing_by_key.request_hash != req_hash:
                raise PaymentConflictError()
            return (
                int(existing_by_key.response_status or status.HTTP_201_CREATED),
                existing_by_key.response_body,
                False,
            )

        locked_inv = _lock_invoice_for_payment(invoice.pk)
        if locked_inv.company_code != actor.company_code:
            raise InvalidInvoiceOperationError("Invoice not found in company scope.")

        existing_after_lock = (
            CustomerPayment.objects.filter(
                company_code=actor.company_code,
                idempotency_key=cleaned_key,
            ).first()
        )
        if existing_after_lock is not None:
            if existing_after_lock.request_hash != req_hash:
                raise PaymentConflictError()
            return (
                int(existing_after_lock.response_status or status.HTTP_201_CREATED),
                existing_after_lock.response_body,
                False,
            )

        if locked_inv.status in (InvoiceStatus.VOID, InvoiceStatus.PAID):
            raise InvalidInvoiceOperationError(
                f"Cannot record payment for invoice in status '{locked_inv.status}'."
            )
        if pay_amount > locked_inv.balance_due:
            raise OverPaymentError(
                f"Payment amount {pay_amount} exceeds invoice balance due {locked_inv.balance_due}."
            )

        payment_number = _next_company_sequence(
            company_code=actor.company_code,
            sequence_name="payment",
            prefix="PAY",
        )
        before_paid = locked_inv.amount_paid
        before_status = locked_inv.status

        locked_inv.amount_paid = _round_money(locked_inv.amount_paid + pay_amount)
        locked_inv.status = (
            InvoiceStatus.PAID
            if locked_inv.amount_paid == locked_inv.total_amount
            else InvoiceStatus.PARTIALLY_PAID
        )
        locked_inv.save(update_fields=["amount_paid", "status", "updated_at"])

        payment = CustomerPayment.objects.create(
            company_code=actor.company_code,
            payment_number=payment_number,
            invoice=locked_inv,
            customer=locked_inv.customer,
            amount=pay_amount,
            currency=locked_inv.currency,
            payment_date=effective_date,
            reference=reference.strip(),
            notes=notes.strip(),
            idempotency_key=cleaned_key,
            request_hash=req_hash,
            created_by=actor,
        )

        je, _ = post_automatic_journal_entry(
            actor=actor,
            source_type="finance.CustomerPayment",
            source_id=str(payment.id),
            event="customer_payment",
            description=f"Customer Payment {payment_number} for {locked_inv.invoice_number}",
            entry_date=effective_date,
            lines=[
                {
                    "account_code": AccountCode.CASH,
                    "debit": pay_amount,
                    "credit": Decimal("0.00"),
                    "description": f"Cash receipt {payment_number}",
                },
                {
                    "account_code": AccountCode.ACCOUNTS_RECEIVABLE,
                    "debit": Decimal("0.00"),
                    "credit": pay_amount,
                    "description": f"AR settlement {locked_inv.invoice_number}",
                },
            ],
            request=request,
        )
        payment.journal_entry = je
        payment.save(update_fields=["journal_entry"])

        fresh_pay = CustomerPayment.objects.select_related(
            "invoice", "customer", "journal_entry"
        ).get(pk=payment.pk)
        payload = json.loads(
            JSONRenderer().render(CustomerPaymentSerializer(fresh_pay).data).decode("utf-8")
        )
        payment.response_status = status.HTTP_201_CREATED
        payment.response_body = payload
        payment.save(update_fields=["response_status", "response_body"])

        record_audit_event(
            action="finance.payment_recorded",
            target_type="finance.CustomerPayment",
            target_id=str(payment.id),
            actor=actor,
            before_values={
                "invoice_status": before_status,
                "invoice_amount_paid": str(before_paid),
            },
            after_values={
                "payment_number": payment.payment_number,
                "invoice_number": locked_inv.invoice_number,
                "amount": str(pay_amount),
                "invoice_status": locked_inv.status,
                "invoice_balance_due": str(locked_inv.balance_due),
            },
            request=request,
            company_code=actor.company_code,
        )
        return status.HTTP_201_CREATED, payload, True


def create_manual_journal(
    *,
    actor,
    description: str,
    lines: list[dict],
    entry_date: date | None = None,
    request: HttpRequest | None = None,
) -> JournalEntry:
    """Create a DRAFT manual journal entry (cannot be posted by its own creator)."""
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
        entry = JournalEntry.objects.create(
            company_code=actor.company_code,
            entry_number=_build_entry_number(),
            entry_date=effective_date,
            period=period,
            status=JournalEntryStatus.DRAFT,
            is_manual=True,
            source_type="",
            source_id="",
            event="",
            description=description.strip()[:255],
            currency=currency,
            created_by=actor,
        )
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
        record_audit_event(
            action="finance.manual_journal_created",
            target_type="finance.JournalEntry",
            target_id=str(entry.id),
            actor=actor,
            after_values={
                "entry_number": entry.entry_number,
                "status": entry.status,
                "period": period.name,
            },
            request=request,
            company_code=actor.company_code,
        )
        return entry


def submit_manual_journal(
    *,
    actor,
    entry: JournalEntry,
    request: HttpRequest | None = None,
) -> JournalEntry:
    """Submit a DRAFT manual journal entry for approval/posting."""
    with transaction.atomic():
        locked = JournalEntry.objects.select_for_update().get(pk=entry.pk)
        if not locked.is_manual or locked.status != JournalEntryStatus.DRAFT:
            raise InvalidJournalTransitionError(
                f"Cannot submit journal entry in status '{locked.status}'."
            )
        before_status = locked.status
        locked.status = JournalEntryStatus.SUBMITTED
        locked.save(update_fields=["status"])
        record_audit_event(
            action="finance.manual_journal_submitted",
            target_type="finance.JournalEntry",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={"status": locked.status, "entry_number": locked.entry_number},
            request=request,
            company_code=actor.company_code,
        )
        return locked


def post_manual_journal(
    *,
    actor,
    entry: JournalEntry,
    request: HttpRequest | None = None,
) -> JournalEntry:
    """Post a SUBMITTED manual journal entry with strict Separation of Duties."""
    with transaction.atomic():
        locked = (
            JournalEntry.objects.select_for_update()
            .prefetch_related("lines__account")
            .get(pk=entry.pk)
        )
        if not locked.is_manual:
            raise InvalidJournalTransitionError("Only manual journal entries follow manual post.")
        if locked.created_by_id == actor.id:
            raise SeparationOfDutiesError()
        if locked.status != JournalEntryStatus.SUBMITTED:
            raise InvalidJournalTransitionError(
                f"Cannot post manual journal in status '{locked.status}'; must be 'submitted'."
            )

        period = _resolve_open_period_for_posting(
            company_code=actor.company_code,
            entry_date=locked.entry_date,
        )
        before_status = locked.status
        locked.period = period
        locked.status = JournalEntryStatus.POSTED
        locked.posted_by = actor
        locked.posted_at = timezone.now()
        locked.save(update_fields=["period", "status", "posted_by", "posted_at"])

        record_audit_event(
            action="finance.manual_journal_posted",
            target_type="finance.JournalEntry",
            target_id=str(locked.id),
            actor=actor,
            before_values={"status": before_status},
            after_values={
                "status": locked.status,
                "entry_number": locked.entry_number,
                "created_by": str(locked.created_by_id),
                "posted_by": str(actor.id),
            },
            request=request,
            company_code=actor.company_code,
        )
        return locked
