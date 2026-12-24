"""Dev-only management command to create one synthetic user per RBAC role from env vars."""
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.accounts.roles import UserRole
from apps.audit.services import record_audit_event

DEV_USER_SPECS = (
    (
        UserRole.SALES,
        "ERP_DEV_SALES_USERNAME",
        "ERP_DEV_SALES_PASSWORD",
        "dev_sales",
        "Omar Ali (Sales)",
    ),
    (
        UserRole.WAREHOUSE,
        "ERP_DEV_WAREHOUSE_USERNAME",
        "ERP_DEV_WAREHOUSE_PASSWORD",
        "dev_warehouse",
        "Bilal Tariq (Warehouse)",
    ),
    (
        UserRole.PROCUREMENT,
        "ERP_DEV_PROCUREMENT_USERNAME",
        "ERP_DEV_PROCUREMENT_PASSWORD",
        "dev_procurement",
        "Sana Siddiqui (Procurement)",
    ),
    (
        UserRole.PRODUCTION,
        "ERP_DEV_PRODUCTION_USERNAME",
        "ERP_DEV_PRODUCTION_PASSWORD",
        "dev_production",
        "Kamran Malik (Production)",
    ),
    (
        UserRole.FINANCE,
        "ERP_DEV_FINANCE_USERNAME",
        "ERP_DEV_FINANCE_PASSWORD",
        "dev_finance",
        "Ayesha Raza (Finance)",
    ),
    (
        UserRole.MANAGER,
        "ERP_DEV_MANAGER_USERNAME",
        "ERP_DEV_MANAGER_PASSWORD",
        "dev_manager",
        "Nadia Khan (Manager)",
    ),
    (
        UserRole.ADMIN,
        "ERP_DEV_ADMIN_USERNAME",
        "ERP_DEV_ADMIN_PASSWORD",
        "dev_admin",
        "Zain Ahmed (Admin)",
    ),
)


def _assert_dev_environment() -> None:
    """Block execution unless running in DEBUG mode with non-production settings."""
    if not getattr(settings, "DEBUG", False):
        raise CommandError(
            "seed_dev_users is strictly dev-only and refuses to run when DEBUG is False."
        )
    settings_module = (os.environ.get("DJANGO_SETTINGS_MODULE") or "").strip().lower()
    if "prod" in settings_module or getattr(settings, "SECURE_SSL_REDIRECT", False):
        raise CommandError(
            "seed_dev_users refuses to run under production settings."
        )


class Command(BaseCommand):
    """Idempotent dev helper that creates one synthetic user per RBAC role from env vars."""

    help = (
        "Dev-only: creates one user per role (sales, warehouse, procurement, production, "
        "finance, manager, admin) reading passwords strictly from ERP_DEV_<ROLE>_PASSWORD."
    )

    def handle(self, *args, **options):
        _assert_dev_environment()

        resolved = []
        for role, user_env, pass_env, default_username, full_name in DEV_USER_SPECS:
            password = os.environ.get(pass_env) or ""
            if not password or password.startswith("CHANGE_ME_"):
                raise CommandError(
                    f"Environment variable '{pass_env}' must be set to a real password "
                    "(not CHANGE_ME_)."
                )
            username = (os.environ.get(user_env) or default_username).strip()
            if not username:
                raise CommandError(f"Username for role '{role}' cannot be blank.")
            resolved.append((role, username, f"{username}@apex-erp.local", full_name, password))

        created_count = 0
        skipped_count = 0
        with transaction.atomic():
            for role, username, email, full_name, password in resolved:
                existing = User.objects.filter(username__iexact=username).first()
                if existing is not None:
                    skipped_count += 1
                    continue

                if role == UserRole.ADMIN:
                    user = User.objects.create_superuser(
                        username=username,
                        email=email,
                        full_name=full_name,
                        password=password,
                    )
                else:
                    user = User.objects.create_user(
                        username=username,
                        email=email,
                        full_name=full_name,
                        password=password,
                        role=role,
                    )
                record_audit_event(
                    action="accounts.dev_user_seeded",
                    target_type="accounts.User",
                    target_id=str(user.id),
                    actor=user,
                    after_values={
                        "username": user.username,
                        "role": user.role,
                    },
                )
                created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Dev users ready (created={created_count}, skipped={skipped_count})."
            )
        )
