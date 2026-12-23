"""Thin DRF API views for Chart of Accounts, periods, journals, invoices, payments, reports."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.finance.permissions import FinancePermission
from apps.finance.selectors import (
    get_account_ledger,
    get_ar_aging,
    get_inventory_valuation_report,
    get_trial_balance,
    list_accounting_periods,
    list_accounts,
    list_customer_payments,
    list_invoices,
    list_journal_entries,
)
from apps.finance.serializers import (
    AccountLedgerQuerySerializer,
    AccountSerializer,
    AccountingPeriodCreateSerializer,
    AccountingPeriodSerializer,
    CustomerPaymentCreateSerializer,
    CustomerPaymentSerializer,
    InvoiceCreateSerializer,
    InvoiceSerializer,
    InvoiceVoidSerializer,
    JournalEntrySerializer,
    JournalReverseSerializer,
    ManualJournalCreateSerializer,
)
from apps.finance.services import (
    close_accounting_period,
    create_accounting_period,
    create_invoice_from_sales_order,
    create_manual_journal,
    ensure_default_chart_of_accounts,
    post_manual_journal,
    record_customer_payment,
    reopen_accounting_period,
    reverse_journal_entry,
    submit_manual_journal,
    void_invoice,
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


class JournalEntryListCreateView(generics.ListCreateAPIView):
    """List journal entries or create a DRAFT manual journal entry."""

    permission_classes = [FinancePermission]

    @property
    def finance_action(self):
        return "write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ManualJournalCreateSerializer
        return JournalEntrySerializer

    def get_queryset(self):
        return list_journal_entries(
            company_code=self.request.user.company_code,
            status=self.request.query_params.get("status"),
            source_type=self.request.query_params.get("source_type"),
            event=self.request.query_params.get("event"),
            period_id=self.request.query_params.get("period_id"),
        )

    @extend_schema(request=ManualJournalCreateSerializer, responses={201: JournalEntrySerializer})
    def post(self, request, *args, **kwargs):
        serializer = ManualJournalCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = create_manual_journal(
            actor=request.user,
            description=serializer.validated_data["description"],
            lines=serializer.validated_data["lines"],
            entry_date=serializer.validated_data.get("entry_date"),
            request=request,
        )
        return Response(JournalEntrySerializer(entry).data, status=status.HTTP_201_CREATED)


class JournalEntryDetailView(generics.RetrieveAPIView):
    """Retrieve a single journal entry with lines within company scope."""

    serializer_class = JournalEntrySerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        return list_journal_entries(company_code=self.request.user.company_code)


class ManualJournalSubmitView(APIView):
    """Submit a DRAFT manual journal entry for posting approval."""

    permission_classes = [FinancePermission]
    finance_action = "write"

    @extend_schema(request=None, responses=JournalEntrySerializer)
    def post(self, request, pk):
        entry = generics.get_object_or_404(
            list_journal_entries(company_code=request.user.company_code),
            pk=pk,
        )
        submitted = submit_manual_journal(actor=request.user, entry=entry, request=request)
        return Response(JournalEntrySerializer(submitted).data, status=status.HTTP_200_OK)


class ManualJournalPostView(APIView):
    """Post a SUBMITTED manual journal entry (creator can never post their own journal)."""

    permission_classes = [FinancePermission]
    finance_action = "approve"

    @extend_schema(request=None, responses=JournalEntrySerializer)
    def post(self, request, pk):
        entry = generics.get_object_or_404(
            list_journal_entries(company_code=request.user.company_code),
            pk=pk,
        )
        posted = post_manual_journal(actor=request.user, entry=entry, request=request)
        return Response(JournalEntrySerializer(posted).data, status=status.HTTP_200_OK)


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


class InvoiceListCreateView(generics.ListCreateAPIView):
    """List invoices or generate one idempotently from a DISPATCHED sales order."""

    permission_classes = [FinancePermission]

    @property
    def finance_action(self):
        return "write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return InvoiceCreateSerializer
        return InvoiceSerializer

    def get_queryset(self):
        return list_invoices(
            company_code=self.request.user.company_code,
            status=self.request.query_params.get("status"),
            customer_id=self.request.query_params.get("customer_id"),
            search=self.request.query_params.get("search"),
        )

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Unique key preventing duplicate invoices on retries.",
            )
        ],
        request=InvoiceCreateSerializer,
        responses={201: InvoiceSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = InvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        http_status, payload, _ = create_invoice_from_sales_order(
            actor=request.user,
            sales_order_id=serializer.validated_data["sales_order_id"],
            idempotency_key=request.headers.get("Idempotency-Key", ""),
            issue_date=serializer.validated_data.get("issue_date"),
            due_date=serializer.validated_data.get("due_date"),
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(payload, status=http_status)


class InvoiceDetailView(generics.RetrieveAPIView):
    """Retrieve a single customer invoice within company scope."""

    serializer_class = InvoiceSerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        return list_invoices(company_code=self.request.user.company_code)


class InvoiceVoidView(APIView):
    """Void an unpaid ISSUED invoice by posting a reversal journal entry."""

    permission_classes = [FinancePermission]
    finance_action = "write"

    @extend_schema(request=InvoiceVoidSerializer, responses=InvoiceSerializer)
    def post(self, request, pk):
        invoice = generics.get_object_or_404(
            list_invoices(company_code=request.user.company_code),
            pk=pk,
        )
        serializer = InvoiceVoidSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        voided = void_invoice(
            actor=request.user,
            invoice=invoice,
            reason=serializer.validated_data["reason"],
            request=request,
        )
        return Response(InvoiceSerializer(voided).data, status=status.HTTP_200_OK)


class CustomerPaymentListCreateView(generics.ListCreateAPIView):
    """List customer payments or idempotently record a partial/full payment."""

    permission_classes = [FinancePermission]

    @property
    def finance_action(self):
        return "write" if self.request.method == "POST" else None

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CustomerPaymentCreateSerializer
        return CustomerPaymentSerializer

    def get_queryset(self):
        return list_customer_payments(
            company_code=self.request.user.company_code,
            invoice_id=self.request.query_params.get("invoice_id"),
            customer_id=self.request.query_params.get("customer_id"),
        )

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Unique key preventing duplicate payments on retries.",
            )
        ],
        request=CustomerPaymentCreateSerializer,
        responses={201: CustomerPaymentSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = CustomerPaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoice = generics.get_object_or_404(
            list_invoices(company_code=request.user.company_code),
            pk=serializer.validated_data["invoice_id"],
        )
        http_status, payload, _ = record_customer_payment(
            actor=request.user,
            invoice=invoice,
            amount=serializer.validated_data["amount"],
            idempotency_key=request.headers.get("Idempotency-Key", ""),
            payment_date=serializer.validated_data.get("payment_date"),
            reference=serializer.validated_data["reference"],
            notes=serializer.validated_data["notes"],
            request=request,
        )
        return Response(payload, status=http_status)


class CustomerPaymentDetailView(generics.RetrieveAPIView):
    """Retrieve a single customer payment within company scope."""

    serializer_class = CustomerPaymentSerializer
    permission_classes = [FinancePermission]

    def get_queryset(self):
        return list_customer_payments(company_code=self.request.user.company_code)


class TrialBalanceReportView(APIView):
    """Generate the posted Trial Balance report for caller's company."""

    permission_classes = [FinancePermission]

    @extend_schema(responses={200: dict})
    def get(self, request):
        data = get_trial_balance(
            company_code=request.user.company_code,
            period_id=request.query_params.get("period_id"),
            as_of_date=request.query_params.get("as_of_date"),
        )
        return Response(data, status=status.HTTP_200_OK)


class AccountLedgerReportView(APIView):
    """Generate the posted chronological Account Ledger with running balance."""

    permission_classes = [FinancePermission]

    @extend_schema(parameters=[AccountLedgerQuerySerializer], responses={200: dict})
    def get(self, request):
        query = AccountLedgerQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        accounts = list_accounts(company_code=request.user.company_code)
        if query.validated_data.get("account_id"):
            account = generics.get_object_or_404(accounts, pk=query.validated_data["account_id"])
        else:
            account = generics.get_object_or_404(
                accounts, code=query.validated_data["account_code"]
            )
        data = get_account_ledger(
            company_code=request.user.company_code,
            account=account,
            start_date=query.validated_data.get("start_date"),
            end_date=query.validated_data.get("end_date"),
        )
        return Response(data, status=status.HTTP_200_OK)


class ARAgingReportView(APIView):
    """Generate Accounts Receivable aging buckets over open invoices."""

    permission_classes = [FinancePermission]

    @extend_schema(responses={200: dict})
    def get(self, request):
        as_of_raw = request.query_params.get("as_of_date")
        as_of = None
        if as_of_raw:
            from datetime import date as dt_date

            as_of = dt_date.fromisoformat(as_of_raw)
        data = get_ar_aging(company_code=request.user.company_code, as_of_date=as_of)
        return Response(data, status=status.HTTP_200_OK)


class InventoryValuationReportView(APIView):
    """Generate inventory sub-ledger valuation report reconciled to GL inventory accounts."""

    permission_classes = [FinancePermission]

    @extend_schema(responses={200: dict})
    def get(self, request):
        data = get_inventory_valuation_report(company_code=request.user.company_code)
        return Response(data, status=status.HTTP_200_OK)
