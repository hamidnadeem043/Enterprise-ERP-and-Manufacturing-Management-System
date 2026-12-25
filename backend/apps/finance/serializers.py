"""DRF input/output serializers for finance accounts, periods, journals, invoices, and payments."""
from decimal import Decimal

from rest_framework import serializers

from apps.finance.models import (
    Account,
    AccountingPeriod,
    CustomerPayment,
    Invoice,
    InvoiceLine,
    JournalEntry,
    JournalLine,
)


class AccountSerializer(serializers.ModelSerializer):
    """Output serializer for a GL account."""

    class Meta:
        model = Account
        fields = [
            "id",
            "company_code",
            "code",
            "name",
            "account_type",
            "normal_balance",
            "is_active",
            "created_at",
        ]
        read_only_fields = fields


class AccountingPeriodSerializer(serializers.ModelSerializer):
    """Output serializer for a fiscal accounting period."""

    closed_by_username = serializers.CharField(
        source="closed_by.username", read_only=True, default=None, allow_null=True
    )
    reopened_by_username = serializers.CharField(
        source="reopened_by.username", read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = AccountingPeriod
        fields = [
            "id",
            "company_code",
            "name",
            "start_date",
            "end_date",
            "status",
            "closed_by",
            "closed_by_username",
            "closed_at",
            "reopened_by",
            "reopened_by_username",
            "reopened_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class AccountingPeriodCreateSerializer(serializers.Serializer):
    """Input validation for creating an open accounting period."""

    name = serializers.CharField(max_length=32, min_length=2, trim_whitespace=True)
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError(
                "end_date must be greater than or equal to start_date."
            )
        return attrs


class JournalLineSerializer(serializers.ModelSerializer):
    """Output serializer for a single double-entry journal line."""

    account_code = serializers.CharField(source="account.code", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)

    class Meta:
        model = JournalLine
        fields = [
            "id",
            "line_number",
            "account",
            "account_code",
            "account_name",
            "debit",
            "credit",
            "description",
        ]
        read_only_fields = fields


class JournalEntrySerializer(serializers.ModelSerializer):
    """Output serializer for a journal entry header with nested lines."""

    period_name = serializers.CharField(source="period.name", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    posted_by_username = serializers.CharField(
        source="posted_by.username", read_only=True, default=None, allow_null=True
    )
    lines = JournalLineSerializer(many=True, read_only=True)

    class Meta:
        model = JournalEntry
        fields = [
            "id",
            "company_code",
            "entry_number",
            "entry_date",
            "period",
            "period_name",
            "status",
            "is_manual",
            "source_type",
            "source_id",
            "event",
            "description",
            "currency",
            "reversed_entry",
            "created_by",
            "created_by_username",
            "posted_by",
            "posted_by_username",
            "posted_at",
            "created_at",
            "lines",
        ]
        read_only_fields = fields


class ManualJournalLineInputSerializer(serializers.Serializer):
    """Input validation for one line of a manual journal entry."""

    account_id = serializers.UUIDField(required=False)
    account_code = serializers.CharField(max_length=16, required=False, trim_whitespace=True)
    debit = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.00"), default=Decimal("0.00")
    )
    credit = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.00"), default=Decimal("0.00")
    )
    description = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )

    def validate(self, attrs):
        if not attrs.get("account_id") and not attrs.get("account_code"):
            raise serializers.ValidationError("Either account_id or account_code is required.")
        dr = attrs["debit"]
        cr = attrs["credit"]
        if (dr > 0 and cr > 0) or (dr == 0 and cr == 0):
            raise serializers.ValidationError(
                "Each line must have either a positive debit or a positive credit."
            )
        return attrs


class ManualJournalCreateSerializer(serializers.Serializer):
    """Input validation for creating a DRAFT manual journal entry."""

    entry_date = serializers.DateField(required=False)
    description = serializers.CharField(max_length=255, min_length=3, trim_whitespace=True)
    lines = ManualJournalLineInputSerializer(many=True, min_length=2, max_length=100)


class JournalReverseSerializer(serializers.Serializer):
    """Input validation for reversing a posted journal entry."""

    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    entry_date = serializers.DateField(required=False)


class InvoiceLineSerializer(serializers.ModelSerializer):
    """Output serializer for a customer invoice line."""

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = InvoiceLine
        fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "quantity",
            "unit_price_snapshot",
            "currency",
            "line_total",
        ]
        read_only_fields = fields


class InvoiceSerializer(serializers.ModelSerializer):
    """Output serializer for a customer invoice."""

    sales_order_number = serializers.CharField(source="sales_order.order_number", read_only=True)
    customer_code = serializers.CharField(source="customer.code", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    balance_due = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    lines = InvoiceLineSerializer(many=True, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id",
            "company_code",
            "invoice_number",
            "sales_order",
            "sales_order_number",
            "customer",
            "customer_code",
            "customer_name",
            "status",
            "currency",
            "issue_date",
            "due_date",
            "tax_rate",
            "subtotal_amount",
            "tax_amount",
            "total_amount",
            "amount_paid",
            "balance_due",
            "journal_entry",
            "void_journal_entry",
            "notes",
            "created_by",
            "voided_by",
            "voided_at",
            "created_at",
            "updated_at",
            "lines",
        ]
        read_only_fields = fields


class InvoiceCreateSerializer(serializers.Serializer):
    """Input validation for generating an invoice from a dispatched SalesOrder."""

    sales_order_id = serializers.UUIDField()
    issue_date = serializers.DateField(required=False)
    due_date = serializers.DateField(required=False)
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class InvoiceVoidSerializer(serializers.Serializer):
    """Optional reason when voiding an unpaid invoice."""

    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class CustomerPaymentSerializer(serializers.ModelSerializer):
    """Output serializer for a customer payment receipt."""

    invoice_number = serializers.CharField(source="invoice.invoice_number", read_only=True)
    customer_code = serializers.CharField(source="customer.code", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)

    class Meta:
        model = CustomerPayment
        fields = [
            "id",
            "company_code",
            "payment_number",
            "invoice",
            "invoice_number",
            "customer",
            "customer_code",
            "customer_name",
            "amount",
            "currency",
            "payment_date",
            "reference",
            "notes",
            "journal_entry",
            "created_by",
            "created_at",
        ]
        read_only_fields = fields


class CustomerPaymentCreateSerializer(serializers.Serializer):
    """Input validation for recording a customer payment against an invoice."""

    invoice_id = serializers.UUIDField()
    amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )
    payment_date = serializers.DateField(required=False)
    reference = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class AccountLedgerQuerySerializer(serializers.Serializer):
    """Query parameters for account ledger report."""

    account_code = serializers.CharField(max_length=16, required=False)
    account_id = serializers.UUIDField(required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)

    def validate(self, attrs):
        if not attrs.get("account_code") and not attrs.get("account_id"):
            raise serializers.ValidationError("Provide account_code or account_id.")
        return attrs
