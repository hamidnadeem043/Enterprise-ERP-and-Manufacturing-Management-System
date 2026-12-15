"""Read-only query helpers for Chart of Accounts, periods, and journal entries."""
from django.db.models import QuerySet

from apps.finance.models import Account, AccountingPeriod, JournalEntry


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
