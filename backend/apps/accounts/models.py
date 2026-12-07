"""Custom User model and RBAC fields for accounts."""
import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.contrib.auth.password_validation import validate_password
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.accounts.roles import UserRole


class UserDeletionForbiddenError(PermissionError):
    """Raised when attempting to hard-delete a user record."""


class ImmutableUserQuerySet(models.QuerySet):
    """Prevent bulk hard-deletes on User records to preserve audit history."""

    def delete(self):
        raise UserDeletionForbiddenError(
            "Users cannot be hard-deleted; deactivate with is_active=False instead."
        )


class UserManager(BaseUserManager.from_queryset(ImmutableUserQuerySet)):
    """Custom manager enforcing non-empty validated passwords and explicit roles."""

    def create_user(
        self,
        *,
        username: str,
        email: str,
        full_name: str,
        password: str,
        role: str = UserRole.SALES,
        company_code: str = "DEFAULT",
        **extra_fields,
    ):
        if not username or not username.strip():
            raise ValueError("Username is required.")
        if not email or not email.strip():
            raise ValueError("Email is required.")
        if not password:
            raise ValueError("Password is required; default passwords are forbidden.")

        normalized_username = username.strip()
        normalized_email = self.normalize_email(email.strip())
        user = self.model(
            username=normalized_username,
            email=normalized_email,
            full_name=full_name.strip(),
            role=role,
            company_code=company_code,
            **extra_fields,
        )
        validate_password(password, user=user)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        username: str,
        email: str,
        full_name: str,
        password: str,
        **extra_fields,
    ):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(
            username=username,
            email=email,
            full_name=full_name,
            password=password,
            role=UserRole.ADMIN,
            **extra_fields,
        )


class User(AbstractBaseUser, PermissionsMixin):
    """Enterprise ERP user with UUID primary key, RBAC role, and lockout tracking."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = models.CharField(max_length=150, unique=True)
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    role = models.CharField(
        max_length=32,
        choices=UserRole.choices,
        default=UserRole.SALES,
        db_index=True,
    )
    company_code = models.CharField(max_length=32, default="DEFAULT", db_index=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    failed_login_attempts = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["email", "full_name"]

    class Meta:
        ordering = ["username"]
        constraints = [
            models.CheckConstraint(
                condition=Q(role__in=UserRole.values),
                name="accounts_user_valid_role",
            ),
            models.CheckConstraint(
                condition=~Q(username=""),
                name="accounts_user_nonempty_username",
            ),
        ]

    @property
    def is_locked(self) -> bool:
        """Return True while the temporary login lockout window is active."""
        return self.locked_until is not None and self.locked_until > timezone.now()

    def delete(self, *args, **kwargs):
        raise UserDeletionForbiddenError(
            "Users cannot be hard-deleted; deactivate with is_active=False instead."
        )

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"
