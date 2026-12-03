"""Read-only query helpers for accounts."""
from django.db.models import QuerySet

from apps.accounts.models import User


def list_users_for_company(*, company_code: str) -> QuerySet[User]:
    """Return all users within the given company scope."""
    return User.objects.filter(company_code=company_code).order_by("username")


def get_user_by_id_for_company(*, user_id, company_code: str) -> User | None:
    """Return a user inside the company scope or None."""
    return User.objects.filter(id=user_id, company_code=company_code).first()
