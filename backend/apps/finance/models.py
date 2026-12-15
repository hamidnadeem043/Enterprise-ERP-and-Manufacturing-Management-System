"""Finance double-entry ledger, Chart of Accounts, and AccountingPeriod models."""
from decimal import Decimal
import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class AccountType(models.TextChoices):
    """Standard financial statement classifications."""

    ASSET = "asset", "Asset"
    LIABILITY = "liability", "Liability"
    EQUITY = "equity", "Equity"
    REVENUE = "revenue", "Revenue"
    EXPENSE = "expense", "Expense"


class NormalBalance(models.TextChoices):
    """Normal balance side for an account."""

    DEBIT = "debit", "Debit"
    CREDIT = "credit", "Credit"


class AccountCode(models.TextChoices):
    """Standard synthetic Chart of Accounts codes for single-company MVP."""

    CASH = "1000", "Cash"
    ACCOUNTS_RECEIVABLE = "1100", "Accounts Receivable"
    RAW_MATERIAL_INVENTORY = "1200", "Raw Material Inventory"
    FINISHED_GOODS_INVENTORY = "1210", "Finished Goods Inventory"
    GRNI = "2000", "Goods Received Not Invoiced"
    SALES_TAX_PAYABLE = "2100", "Sales Tax Payable"
    OPENING_BALANCE_EQUITY = "3000", "Opening Balance Equity"
    REVENUE = "4000", "Revenue"
    COGS = "5000", "Cost of Goods Sold"
    INVENTORY_ADJUSTMENT = "5100", "Inventory Adjustment"


class AccountingPeriodStatus(models.TextChoices):
    """Open or closed status controlling journal posting."""

    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"


class JournalEntryStatus(models.TextChoices):
    """Lifecycle states for journal entries (7a uses posted; 7b adds manual draft/submitted)."""

    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    POSTED = "posted", "Posted"


class Account(models.Model):
    """General ledger account scoped per company."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    code = models.CharField(max_length=16, db_index=True)
    name = models.CharField(max_length=120)
    account_type = models.CharField(max_length=16, choices=AccountType.choices, db_index=True)
    normal_balance = models.CharField(max_length=8, choices=NormalBalance.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "code"],
                name="finance_unique_account_code",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.name}"


class AccountingPeriod(models.Model):
    """Date-bounded fiscal period controlling whether ledger postings are permitted."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    name = models.CharField(max_length=32)
    start_date = models.DateField(db_index=True)
    end_date = models.DateField(db_index=True)
    status = models.CharField(
        max_length=16,
        choices=AccountingPeriodStatus.choices,
        default=AccountingPeriodStatus.OPEN,
        db_index=True,
    )
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="closed_accounting_periods",
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    reopened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reopened_accounting_periods",
    )
    reopened_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_date", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "name"],
                name="finance_unique_period_name",
            ),
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="finance_period_valid_dates",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.status})"


class JournalEntry(models.Model):
    """Double-entry accounting journal header; posted entries are immutable via DB trigger."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    entry_number = models.CharField(max_length=40, db_index=True)
    entry_date = models.DateField(db_index=True)
    period = models.ForeignKey(
        AccountingPeriod,
        on_delete=models.PROTECT,
        related_name="journal_entries",
    )
    status = models.CharField(
        max_length=16,
        choices=JournalEntryStatus.choices,
        default=JournalEntryStatus.DRAFT,
        db_index=True,
    )
    is_manual = models.BooleanField(default=False)
    source_type = models.CharField(max_length=64, blank=True, default="")
    source_id = models.CharField(max_length=64, blank=True, default="")
    event = models.CharField(max_length=64, blank=True, default="")
    description = models.CharField(max_length=255)
    currency = models.CharField(max_length=3, default="USD")
    reversed_entry = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reversal_entry",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_journal_entries",
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="posted_journal_entries",
    )
    posted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-entry_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "entry_number"],
                name="finance_unique_entry_number",
            ),
            models.UniqueConstraint(
                fields=["company_code", "source_type", "source_id", "event"],
                condition=~Q(source_type=""),
                name="finance_unique_source_posting",
            ),
            models.CheckConstraint(
                condition=Q(is_manual=False)
                | Q(posted_by__isnull=True)
                | ~Q(created_by=F("posted_by")),
                name="finance_manual_journal_sod",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.entry_number} ({self.status})"


class JournalLine(models.Model):
    """Single debit or credit line on a double-entry JournalEntry."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entry = models.ForeignKey(
        JournalEntry,
        on_delete=models.PROTECT,
        related_name="lines",
    )
    line_number = models.PositiveIntegerField()
    account = models.ForeignKey(
        Account,
        on_delete=models.PROTECT,
        related_name="journal_lines",
    )
    debit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    credit = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    description = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["line_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["entry", "line_number"],
                name="finance_unique_jline_number",
            ),
            models.CheckConstraint(
                condition=Q(debit__gte=0),
                name="finance_jline_debit_gte_0",
            ),
            models.CheckConstraint(
                condition=Q(credit__gte=0),
                name="finance_jline_credit_gte_0",
            ),
            models.CheckConstraint(
                condition=(Q(debit__gt=0) & Q(credit=0)) | (Q(credit__gt=0) & Q(debit=0)),
                name="finance_jline_xor_debit_credit",
            ),
        ]

    def __str__(self) -> str:
        side = f"DR {self.debit}" if self.debit > 0 else f"CR {self.credit}"
        return f"Line {self.line_number}: {self.account.code} {side}"
