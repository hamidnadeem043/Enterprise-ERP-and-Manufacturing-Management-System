"""Read-only query helpers for customers and sales orders."""
from django.db.models import Q, QuerySet

from apps.accounts.roles import UserRole
from apps.sales.models import Customer, SalesOrder


def list_customers(*, company_code: str) -> QuerySet[Customer]:
    """Return customers scoped to the caller's company."""
    return Customer.objects.filter(company_code=company_code).order_by("code")


def list_sales_orders_for_user(
    *, user, status: str | None = None, search: str | None = None
) -> QuerySet[SalesOrder]:
    """Return sales orders visible to the caller based on role and company."""
    qs = (
        SalesOrder.objects.select_related("customer", "warehouse", "created_by")
        .prefetch_related("lines__product")
        .filter(company_code=user.company_code)
        .order_by("-created_at")
    )
    if user.role == UserRole.SALES:
        qs = qs.filter(created_by=user)
    if status:
        qs = qs.filter(status=status)
    term = (search or "").strip()
    if term:
        qs = qs.filter(Q(order_number__icontains=term) | Q(customer__name__icontains=term))
    return qs


def list_sales_orders_for_company(*, company_code: str) -> QuerySet[SalesOrder]:
    """Return all sales orders in a company (object permission checks ownership)."""
    return (
        SalesOrder.objects.select_related("customer", "warehouse", "created_by")
        .prefetch_related("lines__product")
        .filter(company_code=company_code)
        .order_by("-created_at")
    )
