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
        indexes = [
            models.Index(
                fields=["company_code", "status"],
                name="finance_je_company_status_idx",
            ),
            models.Index(
                fields=["company_code", "is_manual", "status"],
                name="finance_je_manual_status_idx",
            ),
        ]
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
        indexes = [
            models.Index(
                fields=["entry", "account", "debit", "credit"],
                name="finance_jl_covering_idx",
            ),
        ]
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


class CompanySequence(models.Model):
    """Per-company locked counter for sequential document numbers (invoices, payments)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    sequence_name = models.CharField(max_length=32)
    next_number = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "sequence_name"],
                name="finance_unique_company_sequence",
            ),
            models.CheckConstraint(
                condition=Q(next_number__gte=1),
                name="finance_sequence_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.company_code}:{self.sequence_name}={self.next_number}"


class InvoiceStatus(models.TextChoices):
    """Lifecycle states for a customer sales invoice."""

    ISSUED = "issued", "Issued"
    PARTIALLY_PAID = "partially_paid", "Partially Paid"
    PAID = "paid", "Paid"
    VOID = "void", "Void"


class Invoice(models.Model):
    """Customer invoice generated 1:1 from a dispatched SalesOrder."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    invoice_number = models.CharField(max_length=40, db_index=True)
    sales_order = models.OneToOneField(
        "sales.SalesOrder",
        on_delete=models.PROTECT,
        related_name="invoice",
    )
    customer = models.ForeignKey(
        "sales.Customer",
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    status = models.CharField(
        max_length=24,
        choices=InvoiceStatus.choices,
        default=InvoiceStatus.ISSUED,
        db_index=True,
    )
    currency = models.CharField(max_length=3, default="USD")
    issue_date = models.DateField(db_index=True)
    due_date = models.DateField(db_index=True)
    tax_rate = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal("0.0000"))
    subtotal_amount = models.DecimalField(max_digits=14, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=14, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    journal_entry = models.ForeignKey(
        JournalEntry,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    void_journal_entry = models.ForeignKey(
        JournalEntry,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="voided_invoices",
    )
    notes = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_invoices",
    )
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="voided_invoices",
    )
    voided_at = models.DateTimeField(null=True, blank=True)
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issue_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "invoice_number"],
                name="finance_unique_invoice_number",
            ),
            models.UniqueConstraint(
                fields=["company_code", "idempotency_key"],
                name="finance_unique_invoice_idempotency",
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gt=0),
                name="finance_invoice_total_gt_0",
            ),
            models.CheckConstraint(
                condition=Q(amount_paid__gte=0) & Q(amount_paid__lte=F("total_amount")),
                name="finance_invoice_paid_bounds",
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=F("issue_date")),
                name="finance_invoice_valid_due_date",
            ),
        ]

    @property
    def balance_due(self) -> Decimal:
        """Outstanding Accounts Receivable balance on this invoice."""
        if self.status == InvoiceStatus.VOID:
            return Decimal("0.00")
        return self.total_amount - self.amount_paid

    def __str__(self) -> str:
        return f"{self.invoice_number} ({self.status})"


class InvoiceLine(models.Model):
    """Snapshot line copied from a dispatched SalesOrderLine."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="lines",
    )
    product = models.ForeignKey(
        "inventory.Product",
        on_delete=models.PROTECT,
        related_name="invoice_lines",
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    unit_price_snapshot = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.invoice.invoice_number} - {self.product.sku} x {self.quantity}"


class CustomerPayment(models.Model):
    """Customer receipt applied against an issued/partially paid Invoice."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    payment_number = models.CharField(max_length=40, db_index=True)
    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    customer = models.ForeignKey(
        "sales.Customer",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    payment_date = models.DateField(db_index=True)
    reference = models.CharField(max_length=64, blank=True, default="")
    notes = models.CharField(max_length=255, blank=True, default="")
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    journal_entry = models.ForeignKey(
        JournalEntry,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="customer_payments",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_payments",
    )
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-payment_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company_code", "payment_number"],
                name="finance_unique_payment_number",
            ),
            models.UniqueConstraint(
                fields=["company_code", "idempotency_key"],
                name="finance_unique_payment_idempotency",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="finance_payment_amount_gt_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.payment_number}: {self.amount} {self.currency}"
