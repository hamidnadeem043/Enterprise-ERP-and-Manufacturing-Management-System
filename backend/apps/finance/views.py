"""Thin DRF API views for Chart of Accounts, accounting periods, and journal entries."""
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.finance.permissions import FinancePermission
from apps.finance.selectors import list_accounting_periods, list_accounts, list_journal_entries
from apps.finance.serializers import (
    AccountSerializer,
    AccountingPeriodCreateSerializer,
    AccountingPeriodSerializer,
    JournalEntrySerializer,
    JournalReverseSerializer,
)
from apps.finance.services import (
    close_accounting_period,
    create_accounting_period,
    ensure_default_chart_of_accounts,
    reopen_accounting_period,
    reverse_journal_entry,
)


class AccountListView(generics.ListAPIView):
    """List Chart of Accounts entries within company scope."""

    serializer_class = AccountSerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        return list_accounts(
            company_code=self.request.user.company_code,
            account_type=self.request.query_params.get("account_type"),
        )


class AccountDetailView(generics.RetrieveAPIView):
    """Retrieve a single GL account within company scope."""

    serializer_class = AccountSerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        return list_accounts(company_code=self.request.user.company_code)


class AccountSeedView(APIView):
    """Idempotently ensure the default Chart of Accounts exists for caller's company."""

    permission_classes = [FinancePermission]
    finance_action = "write"

    @extend_schema(request=None, responses=AccountSerializer(many=True))
    def post(self, request):
        ensure_default_chart_of_accounts(company_code=request.user.company_code)
        accounts = list_accounts(company_code=request.user.company_code)
        return Response(AccountSerializer(accounts, many=True).data, status=status.HTTP_200_OK)


class AccountingPeriodListCreateView(generics.ListCreateAPIView):
    """List accounting periods or create a new open period."""

    permission_classes = [FinancePermission]

    @property
    def finance_action(self):
        return "write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AccountingPeriodCreateSerializer
        return AccountingPeriodSerializer

    def get_queryset(self):
        return list_accounting_periods(
            company_code=self.request.user.company_code,
            status=self.request.query_params.get("status"),
        )

    @extend_schema(
        request=AccountingPeriodCreateSerializer, responses={201: AccountingPeriodSerializer}
    )
    def post(self, request, *args, **kwargs):
        serializer = AccountingPeriodCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        period = create_accounting_period(
            actor=request.user,
            name=serializer.validated_data["name"],
            start_date=serializer.validated_data["start_date"],
            end_date=serializer.validated_data["end_date"],
            request=request,
        )
        return Response(AccountingPeriodSerializer(period).data, status=status.HTTP_201_CREATED)


class AccountingPeriodDetailView(generics.RetrieveAPIView):
    """Retrieve a single accounting period within company scope."""

    serializer_class = AccountingPeriodSerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        return list_accounting_periods(company_code=self.request.user.company_code)


class AccountingPeriodCloseView(APIView):
    """Close an OPEN accounting period (manager or finance role)."""

    permission_classes = [FinancePermission]
    finance_action = "period_manage"

    @extend_schema(request=None, responses=AccountingPeriodSerializer)
    def post(self, request, pk):
        period = generics.get_object_or_404(
            list_accounting_periods(company_code=request.user.company_code),
            pk=pk,
        )
        closed = close_accounting_period(actor=request.user, period=period, request=request)
        return Response(AccountingPeriodSerializer(closed).data, status=status.HTTP_200_OK)


class AccountingPeriodReopenView(APIView):
    """Reopen a CLOSED accounting period (manager or finance role)."""

    permission_classes = [FinancePermission]
    finance_action = "period_manage"

    @extend_schema(request=None, responses=AccountingPeriodSerializer)
    def post(self, request, pk):
        period = generics.get_object_or_404(
            list_accounting_periods(company_code=request.user.company_code),
            pk=pk,
        )
        reopened = reopen_accounting_period(actor=request.user, period=period, request=request)
        return Response(AccountingPeriodSerializer(reopened).data, status=status.HTTP_200_OK)


class JournalEntryListView(generics.ListAPIView):
    """List posted and draft journal entries within company scope."""

    serializer_class = JournalEntrySerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        return list_journal_entries(
            company_code=self.request.user.company_code,
            status=self.request.query_params.get("status"),
            source_type=self.request.query_params.get("source_type"),
            event=self.request.query_params.get("event"),
            period_id=self.request.query_params.get("period_id"),
        )


class JournalEntryDetailView(generics.RetrieveAPIView):
    """Retrieve a single journal entry with lines within company scope."""

    serializer_class = JournalEntrySerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        return list_journal_entries(company_code=self.request.user.company_code)


class JournalEntryReverseView(APIView):
    """Create a posted reversal entry for an existing posted journal entry."""

    permission_classes = [FinancePermission]
    finance_action = "write"

    @extend_schema(request=JournalReverseSerializer, responses={201: JournalEntrySerializer})
    def post(self, request, pk):
        entry = generics.get_object_or_404(
            list_journal_entries(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = JournalReverseSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        reversal = reverse_journal_entry(
            actor=request.user,
            entry=entry,
            reason=serializer.validated_data["reason"],
            entry_date=serializer.validated_data.get("entry_date"),
            request=request,
        )
        return Response(JournalEntrySerializer(reversal).data, status=status.HTTP_201_CREATED)
