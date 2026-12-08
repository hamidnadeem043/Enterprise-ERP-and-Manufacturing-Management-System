"""Create an initial admin user strictly from environment variables (no default password)."""
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.audit.services import record_audit_event


class Command(BaseCommand):
    """Idempotent bootstrap command for the initial system administrator."""

    help = (
        "Create an initial admin user from ERP_INITIAL_ADMIN_USERNAME, "
        "ERP_INITIAL_ADMIN_EMAIL, and ERP_INITIAL_ADMIN_PASSWORD."
    )

    def handle(self, *args, **options):
        username = (os.environ.get("ERP_INITIAL_ADMIN_USERNAME") or "").strip()
        email = (os.environ.get("ERP_INITIAL_ADMIN_EMAIL") or "").strip()
        password = os.environ.get("ERP_INITIAL_ADMIN_PASSWORD") or ""
        full_name = (
            os.environ.get("ERP_INITIAL_ADMIN_FULL_NAME") or "ERP Administrator"
        ).strip()

        for env_name, val in (
            ("ERP_INITIAL_ADMIN_USERNAME", username),
            ("ERP_INITIAL_ADMIN_EMAIL", email),
            ("ERP_INITIAL_ADMIN_PASSWORD", password),
        ):
            if not val or val.startswith("CHANGE_ME_"):
                raise CommandError(
                    f"Environment variable '{env_name}' must be set to a real value."
                )

        existing = User.objects.filter(username__iexact=username).first()
        if existing is not None:
            self.stdout.write(
                self.style.WARNING(f"Admin user '{existing.username}' already exists; skipping.")
            )
            return

        try:
            with transaction.atomic():
                admin = User.objects.create_superuser(
                    username=username,
                    email=email,
                    full_name=full_name,
                    password=password,
                )
                record_audit_event(
                    action="accounts.initial_admin_created",
                    target_type="accounts.User",
                    target_id=str(admin.id),
                    actor=admin,
                    after_values={
                        "username": admin.username,
                        "email": admin.email,
                        "role": admin.role,
                    },
                )
        except Exception as exc:
            raise CommandError(f"Failed to create initial admin user: {exc}") from exc

        self.stdout.write(
            self.style.SUCCESS(f"Created initial admin user '{admin.username}' ({admin.id}).")
        )
