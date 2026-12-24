"""Authentication, JWT rotation/blacklisting, lockout, and user administration services."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed, ValidationError
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.audit.services import record_audit_event


class AccountLockedError(APIException):
    """HTTP 423 Locked when an account is within its lockout window."""

    status_code = status.HTTP_423_LOCKED
    default_detail = "Account is temporarily locked due to repeated failed login attempts."
    default_code = "account_locked"


def _build_refresh_token(user: User) -> RefreshToken:
    refresh = RefreshToken.for_user(user)
    refresh["role"] = user.role
    refresh["company_code"] = user.company_code
    return refresh


def authenticate_and_issue_tokens(
    *,
    username: str,
    password: str,
    request: HttpRequest | None = None,
) -> tuple[User, str, str]:
    """Authenticate credentials with Argon2, enforce lockout, and issue JWT pair."""
    cleaned_username = username.strip()
    error_to_raise: Exception | None = None

    with transaction.atomic():
        user = User.objects.select_for_update().filter(username__iexact=cleaned_username).first()

        if user is None:
            record_audit_event(
                action="auth.login_failed",
                target_type="accounts.User",
                actor_username=cleaned_username,
                after_values={"reason": "unknown_username"},
                request=request,
            )
            error_to_raise = AuthenticationFailed("Invalid credentials.")
        elif user.is_locked:
            if user.check_password(password):
                record_audit_event(
                    action="auth.login_blocked_locked",
                    target_type="accounts.User",
                    target_id=str(user.id),
                    actor=user,
                    after_values={"locked_until": user.locked_until.isoformat()},
                    request=request,
                    company_code=user.company_code,
                )
                error_to_raise = AccountLockedError()
            else:
                record_audit_event(
                    action="auth.login_failed",
                    target_type="accounts.User",
                    target_id=str(user.id),
                    actor_username=user.username,
                    actor_role=user.role,
                    after_values={"reason": "invalid_password_while_locked"},
                    request=request,
                    company_code=user.company_code,
                )
                error_to_raise = AuthenticationFailed("Invalid credentials.")
        elif not user.is_active:
            record_audit_event(
                action="auth.login_failed_inactive",
                target_type="accounts.User",
                target_id=str(user.id),
                actor_username=user.username,
                actor_role=user.role,
                request=request,
                company_code=user.company_code,
            )
            error_to_raise = AuthenticationFailed("Invalid credentials.")
        elif not user.check_password(password):
            max_attempts = getattr(settings, "ACCOUNT_LOCKOUT_MAX_ATTEMPTS", 5)
            lockout_minutes = getattr(settings, "ACCOUNT_LOCKOUT_DURATION_MINUTES", 15)

            before_attempts = user.failed_login_attempts
            user.failed_login_attempts += 1

            if user.failed_login_attempts >= max_attempts:
                user.locked_until = timezone.now() + timedelta(minutes=lockout_minutes)
                user.save(update_fields=["failed_login_attempts", "locked_until", "updated_at"])
                record_audit_event(
                    action="auth.account_locked",
                    target_type="accounts.User",
                    target_id=str(user.id),
                    actor_username=user.username,
                    actor_role=user.role,
                    before_values={"failed_login_attempts": before_attempts},
                    after_values={
                        "failed_login_attempts": user.failed_login_attempts,
                        "locked_until": user.locked_until.isoformat(),
                    },
                    request=request,
                    company_code=user.company_code,
                )
            else:
                user.save(update_fields=["failed_login_attempts", "updated_at"])
                record_audit_event(
                    action="auth.login_failed",
                    target_type="accounts.User",
                    target_id=str(user.id),
                    actor_username=user.username,
                    actor_role=user.role,
                    before_values={"failed_login_attempts": before_attempts},
                    after_values={"failed_login_attempts": user.failed_login_attempts},
                    request=request,
                    company_code=user.company_code,
                )
            error_to_raise = AuthenticationFailed("Invalid credentials.")
        else:
            # Successful login: clear lockout counters and issue JWT pair.
            user.failed_login_attempts = 0
            user.locked_until = None
            user.last_login = timezone.now()
            user.save(
                update_fields=[
                    "failed_login_attempts",
                    "locked_until",
                    "last_login",
                    "updated_at",
                ]
            )

            refresh = _build_refresh_token(user)
            record_audit_event(
                action="auth.login_success",
                target_type="accounts.User",
                target_id=str(user.id),
                actor=user,
                request=request,
                company_code=user.company_code,
            )
            return user, str(refresh.access_token), str(refresh)

    raise error_to_raise


def check_refresh_cookie_session(*, raw_refresh_token: str | None) -> bool:
    """Return True if a non-blacklisted, active-user refresh cookie exists without mutating it."""
    if not raw_refresh_token:
        return False

    try:
        token = RefreshToken(raw_refresh_token)
        token.check_blacklist()
        user_id = token.get("user_id")
    except TokenError:
        return False

    if not user_id:
        return False

    user = (
        User.objects.filter(id=user_id)
        .only("id", "is_active", "locked_until")
        .first()
    )
    if user is None or not user.is_active or user.is_locked:
        return False
    return True


def refresh_access_token(
    *,
    raw_refresh_token: str | None,
    request: HttpRequest | None = None,
) -> tuple[User, str, str]:
    """Validate and rotate an HttpOnly refresh token, blacklisting the old token."""
    if not raw_refresh_token:
        record_audit_event(
            action="auth.refresh_failed",
            target_type="accounts.User",
            after_values={"reason": "missing_refresh_cookie"},
            request=request,
        )
        raise AuthenticationFailed("Refresh token cookie is missing.")

    try:
        old_token = RefreshToken(raw_refresh_token)
        user_id = old_token.get("user_id")
    except TokenError:
        record_audit_event(
            action="auth.refresh_failed",
            target_type="accounts.User",
            after_values={"reason": "invalid_or_blacklisted_token"},
            request=request,
        )
        raise AuthenticationFailed("Invalid or expired refresh token.")

    error_to_raise: Exception | None = None
    with transaction.atomic():
        user = User.objects.select_for_update().filter(id=user_id).first()
        if user is None or not user.is_active or user.is_locked:
            record_audit_event(
                action="auth.refresh_failed",
                target_type="accounts.User",
                target_id=str(user_id or ""),
                after_values={"reason": "user_unavailable_or_locked"},
                request=request,
            )
            error_to_raise = AuthenticationFailed("Invalid or expired refresh token.")
        else:
            old_token.blacklist()
            new_refresh = _build_refresh_token(user)

            record_audit_event(
                action="auth.token_refreshed",
                target_type="accounts.User",
                target_id=str(user.id),
                actor=user,
                request=request,
                company_code=user.company_code,
            )
            return user, str(new_refresh.access_token), str(new_refresh)

    raise error_to_raise


def logout_user(
    *,
    user: User,
    raw_refresh_token: str | None,
    request: HttpRequest | None = None,
) -> None:
    """Blacklist the current refresh token (if present) and audit the logout."""
    with transaction.atomic():
        if raw_refresh_token:
            try:
                token = RefreshToken(raw_refresh_token)
                token.blacklist()
            except TokenError:
                pass

        record_audit_event(
            action="auth.logout",
            target_type="accounts.User",
            target_id=str(user.id),
            actor=user,
            request=request,
            company_code=user.company_code,
        )


def create_user(
    *,
    actor: User,
    username: str,
    email: str,
    full_name: str,
    password: str,
    role: str,
    request: HttpRequest | None = None,
) -> User:
    """Create a new user within the actor's company scope and audit the action."""
    with transaction.atomic():
        try:
            user = User.objects.create_user(
                username=username,
                email=email,
                full_name=full_name,
                password=password,
                role=role,
                company_code=actor.company_code,
            )
        except Exception as exc:
            if hasattr(exc, "messages"):
                raise ValidationError({"password": exc.messages})
            raise

        record_audit_event(
            action="accounts.user_created",
            target_type="accounts.User",
            target_id=str(user.id),
            actor=actor,
            after_values={
                "username": user.username,
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role,
                "is_active": user.is_active,
            },
            request=request,
            company_code=actor.company_code,
        )
        return user


def update_user(
    *,
    actor: User,
    target_user: User,
    role: str | None = None,
    is_active: bool | None = None,
    unlock: bool = False,
    full_name: str | None = None,
    request: HttpRequest | None = None,
) -> User:
    """Update a user's role, status, or lockout state with audit logging."""
    with transaction.atomic():
        locked_target = User.objects.select_for_update().get(pk=target_user.pk)

        if actor.id == locked_target.id:
            if is_active is False:
                raise ValidationError({"is_active": "Administrators cannot deactivate themselves."})
            if role is not None and role != locked_target.role:
                raise ValidationError({"role": "Administrators cannot change their own role."})

        before_values = {
            "role": locked_target.role,
            "is_active": locked_target.is_active,
            "full_name": locked_target.full_name,
            "locked_until": (
                locked_target.locked_until.isoformat() if locked_target.locked_until else None
            ),
        }

        changed_fields = []
        role_changed = False
        if role is not None and role != locked_target.role:
            locked_target.role = role
            changed_fields.append("role")
            role_changed = True
        if is_active is not None and is_active != locked_target.is_active:
            locked_target.is_active = is_active
            changed_fields.append("is_active")
        if full_name is not None and full_name.strip() != locked_target.full_name:
            locked_target.full_name = full_name.strip()
            changed_fields.append("full_name")
        if unlock:
            locked_target.failed_login_attempts = 0
            locked_target.locked_until = None
            changed_fields.extend(["failed_login_attempts", "locked_until"])

        if changed_fields:
            changed_fields.append("updated_at")
            locked_target.save(update_fields=changed_fields)

            after_values = {
                "role": locked_target.role,
                "is_active": locked_target.is_active,
                "full_name": locked_target.full_name,
                "locked_until": (
                    locked_target.locked_until.isoformat() if locked_target.locked_until else None
                ),
            }
            record_audit_event(
                action="accounts.role_changed" if role_changed else "accounts.user_updated",
                target_type="accounts.User",
                target_id=str(locked_target.id),
                actor=actor,
                before_values=before_values,
                after_values=after_values,
                request=request,
                company_code=actor.company_code,
            )

        return locked_target


def change_own_password(
    *,
    user: User,
    current_password: str,
    new_password: str,
    request: HttpRequest | None = None,
) -> None:
    """Validate and update the authenticated user's password with Argon2."""
    with transaction.atomic():
        locked_user = User.objects.select_for_update().get(pk=user.pk)
        if not locked_user.check_password(current_password):
            raise ValidationError({"current_password": "Current password is incorrect."})
        try:
            validate_password(new_password, user=locked_user)
        except Exception as exc:
            raise ValidationError({"new_password": getattr(exc, "messages", [str(exc)])})

        locked_user.set_password(new_password)
        locked_user.save(update_fields=["password", "updated_at"])
        record_audit_event(
            action="accounts.password_changed",
            target_type="accounts.User",
            target_id=str(locked_user.id),
            actor=locked_user,
            request=request,
            company_code=locked_user.company_code,
        )


def unlock_user(
    *,
    actor: User,
    target_user: User,
    request: HttpRequest | None = None,
) -> User:
    """Explicit admin unlock operation clearing lockout counters with audit logging."""
    with transaction.atomic():
        locked_target = User.objects.select_for_update().get(pk=target_user.pk)
        before_values = {
            "failed_login_attempts": locked_target.failed_login_attempts,
            "locked_until": (
                locked_target.locked_until.isoformat() if locked_target.locked_until else None
            ),
        }
        locked_target.failed_login_attempts = 0
        locked_target.locked_until = None
        locked_target.save(update_fields=["failed_login_attempts", "locked_until", "updated_at"])

        record_audit_event(
            action="accounts.user_unlocked",
            target_type="accounts.User",
            target_id=str(locked_target.id),
            actor=actor,
            before_values=before_values,
            after_values={"failed_login_attempts": 0, "locked_until": None},
            request=request,
            company_code=actor.company_code,
        )
        return locked_target
