"""URL routing for finance under /api/v1/finance/."""
from django.urls import path

from apps.finance.views import (
    AccountDetailView,
    AccountingPeriodCloseView,
    AccountingPeriodDetailView,
    AccountingPeriodListCreateView,
    AccountingPeriodReopenView,
    AccountListView,
    AccountSeedView,
    JournalEntryDetailView,
    JournalEntryListView,
    JournalEntryReverseView,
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
    path("journal-entries/", JournalEntryListView.as_view(), name="journal-list"),
    path("journal-entries/<uuid:pk>/", JournalEntryDetailView.as_view(), name="journal-detail"),
    path(
        "journal-entries/<uuid:pk>/reverse/",
        JournalEntryReverseView.as_view(),
        name="journal-reverse",
    ),
]
