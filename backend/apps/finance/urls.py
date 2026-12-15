"""URL routing for finance under /api/v1/finance/."""
from django.urls import path

from apps.finance.views import (
    ARAgingReportView,
    AccountDetailView,
    AccountingPeriodCloseView,
    AccountingPeriodDetailView,
    AccountingPeriodListCreateView,
    AccountingPeriodReopenView,
    AccountLedgerReportView,
    AccountListView,
    AccountSeedView,
    CustomerPaymentDetailView,
    CustomerPaymentListCreateView,
    InventoryValuationReportView,
    InvoiceDetailView,
    InvoiceListCreateView,
    InvoiceVoidView,
    JournalEntryDetailView,
    JournalEntryListCreateView,
    JournalEntryReverseView,
    ManualJournalPostView,
    ManualJournalSubmitView,
    TrialBalanceReportView,
)

app_name = "finance"

urlpatterns = [
    path("accounts/", AccountListView.as_view(), name="account-list"),
    path("accounts/seed/", AccountSeedView.as_view(), name="account-seed"),
    path("accounts/<uuid:pk>/", AccountDetailView.as_view(), name="account-detail"),
    path("periods/", AccountingPeriodListCreateView.as_view(), name="period-list-create"),
    path("periods/<uuid:pk>/", AccountingPeriodDetailView.as_view(), name="period-detail"),
    path("periods/<uuid:pk>/close/", AccountingPeriodCloseView.as_view(), name="period-close"),
    path("periods/<uuid:pk>/reopen/", AccountingPeriodReopenView.as_view(), name="period-reopen"),
    path("journal-entries/", JournalEntryListCreateView.as_view(), name="journal-list-create"),
    path("journal-entries/<uuid:pk>/", JournalEntryDetailView.as_view(), name="journal-detail"),
    path(
        "journal-entries/<uuid:pk>/submit/",
        ManualJournalSubmitView.as_view(),
        name="journal-submit",
    ),
    path(
        "journal-entries/<uuid:pk>/post/",
        ManualJournalPostView.as_view(),
        name="journal-post",
    ),
    path(
        "journal-entries/<uuid:pk>/reverse/",
        JournalEntryReverseView.as_view(),
        name="journal-reverse",
    ),
    path("invoices/", InvoiceListCreateView.as_view(), name="invoice-list-create"),
    path("invoices/<uuid:pk>/", InvoiceDetailView.as_view(), name="invoice-detail"),
    path("invoices/<uuid:pk>/void/", InvoiceVoidView.as_view(), name="invoice-void"),
    path("payments/", CustomerPaymentListCreateView.as_view(), name="payment-list-create"),
    path("payments/<uuid:pk>/", CustomerPaymentDetailView.as_view(), name="payment-detail"),
    path("reports/trial-balance/", TrialBalanceReportView.as_view(), name="report-trial-balance"),
    path(
        "reports/account-ledger/",
        AccountLedgerReportView.as_view(),
        name="report-account-ledger",
    ),
    path("reports/ar-aging/", ARAgingReportView.as_view(), name="report-ar-aging"),
    path(
        "reports/inventory-valuation/",
        InventoryValuationReportView.as_view(),
        name="report-inventory-valuation",
    ),
]
