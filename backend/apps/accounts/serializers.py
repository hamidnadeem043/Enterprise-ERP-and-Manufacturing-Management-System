"""DRF input/output serializers for accounts and authentication."""
from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.roles import UserRole


class UserPublicSerializer(serializers.ModelSerializer):
    """Safe user representation (never exposes password hash or secrets)."""

    is_locked = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "full_name",
            "role",
            "company_code",
            "is_active",
            "is_locked",
            "last_login",
            "created_at",
        ]
        read_only_fields = fields


class LoginRequestSerializer(serializers.Serializer):
    """Credentials payload for login."""

    username = serializers.CharField(max_length=150, trim_whitespace=True)
    password = serializers.CharField(max_length=256, write_only=True, trim_whitespace=False)


class LoginResponseSerializer(serializers.Serializer):
    """Login and refresh response (access token in body only; refresh in HttpOnly cookie)."""

    access = serializers.CharField()
    csrf_token = serializers.CharField(required=False)
    user = UserPublicSerializer()


class CsrfTokenResponseSerializer(serializers.Serializer):
    """Response payload for CSRF initialization endpoint."""

    csrf_token = serializers.CharField()


class SessionStatusResponseSerializer(serializers.Serializer):
    """Non-mutating boolean response for SPA boot session check."""

    authenticated = serializers.BooleanField()


class MessageResponseSerializer(serializers.Serializer):
    """Simple confirmation response payload."""

    detail = serializers.CharField()


class UserCreateSerializer(serializers.Serializer):
    """Admin-only user creation serializer."""

    username = serializers.CharField(max_length=150, min_length=3, trim_whitespace=True)
    email = serializers.EmailField(max_length=254)
    full_name = serializers.CharField(max_length=150, min_length=2, trim_whitespace=True)
    password = serializers.CharField(max_length=256, min_length=12, write_only=True)
    role = serializers.ChoiceField(choices=UserRole.choices)

    def validate_username(self, value: str) -> str:
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Username is already taken.")
        return value

    def validate_email(self, value: str) -> str:
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Email is already registered.")
        return value.lower()


class UserUpdateSerializer(serializers.Serializer):
    """Admin-only user update serializer."""

    full_name = serializers.CharField(max_length=150, min_length=2, required=False)
    role = serializers.ChoiceField(choices=UserRole.choices, required=False)
    is_active = serializers.BooleanField(required=False)
    unlock = serializers.BooleanField(required=False, default=False)


class ChangePasswordSerializer(serializers.Serializer):
    """Self-service password change payload."""

    current_password = serializers.CharField(max_length=256, write_only=True)
    new_password = serializers.CharField(max_length=256, min_length=12, write_only=True)
