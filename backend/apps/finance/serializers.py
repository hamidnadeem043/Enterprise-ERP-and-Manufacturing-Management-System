"""DRF input/output serializers for Chart of Accounts, accounting periods, and journals."""
from rest_framework import serializers

from apps.finance.models import Account, AccountingPeriod, JournalEntry, JournalLine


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
        source="closed_by.username", read_only=True, default=None
    )
    reopened_by_username = serializers.CharField(
        source="reopened_by.username", read_only=True, default=None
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
        source="posted_by.username", read_only=True, default=None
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


class JournalReverseSerializer(serializers.Serializer):
    """Input validation for reversing a posted journal entry."""

    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    entry_date = serializers.DateField(required=False)
