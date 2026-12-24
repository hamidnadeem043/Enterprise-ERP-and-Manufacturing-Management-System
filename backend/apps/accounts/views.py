"""Thin DRF API views for authentication, cookies, and RBAC user management."""
from django.conf import settings
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsSelfOrAdminOrManager, RolePermission
from apps.accounts.roles import UserRole
from apps.accounts.selectors import list_users_for_company
from apps.accounts.serializers import (
    ChangePasswordSerializer,
    CsrfTokenResponseSerializer,
    LoginRequestSerializer,
    LoginResponseSerializer,
    MessageResponseSerializer,
    SessionStatusResponseSerializer,
    UserCreateSerializer,
    UserPublicSerializer,
    UserUpdateSerializer,
)
from apps.accounts.services import (
    authenticate_and_issue_tokens,
    change_own_password,
    check_refresh_cookie_session,
    create_user,
    logout_user,
    refresh_access_token,
    unlock_user,
    update_user,
)
from apps.accounts.throttles import LoginRateThrottle, SessionRateThrottle


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    max_age = int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds())
    response.set_cookie(
        key=settings.JWT_REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=max_age,
        path=settings.JWT_REFRESH_COOKIE_PATH,
        secure=settings.JWT_REFRESH_COOKIE_SECURE,
        httponly=settings.JWT_REFRESH_COOKIE_HTTPONLY,
        samesite=settings.JWT_REFRESH_COOKIE_SAMESITE,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.JWT_REFRESH_COOKIE_NAME,
        path=settings.JWT_REFRESH_COOKIE_PATH,
        samesite=settings.JWT_REFRESH_COOKIE_SAMESITE,
    )


class CsrfTokenView(APIView):
    """Issue a CSRF cookie and token for SPA cookie-protected auth requests."""

    permission_classes = [AllowAny]

    @extend_schema(responses=CsrfTokenResponseSerializer, auth=[])
    def get(self, request):
        token = get_token(request)
        return Response({"csrf_token": token}, status=status.HTTP_200_OK)


class SessionStatusView(APIView):
    """Non-mutating boot check for whether an HttpOnly refresh session cookie is valid."""

    permission_classes = [AllowAny]
    throttle_classes = [SessionRateThrottle]

    @extend_schema(responses=SessionStatusResponseSerializer, auth=[])
    def get(self, request):
        raw_refresh = request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        is_authenticated = check_refresh_cookie_session(raw_refresh_token=raw_refresh)
        return Response({"authenticated": is_authenticated}, status=status.HTTP_200_OK)


class LoginView(APIView):
    """Public login endpoint: returns memory-only access JWT and sets HttpOnly refresh cookie."""

    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    @extend_schema(
        request=LoginRequestSerializer,
        responses=LoginResponseSerializer,
        auth=[],
    )
    def post(self, request):
        serializer = LoginRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user, access_token, refresh_token = authenticate_and_issue_tokens(
            username=serializer.validated_data["username"],
            password=serializer.validated_data["password"],
            request=request,
        )

        csrf_token = get_token(request)
        response = Response(
            {
                "access": access_token,
                "csrf_token": csrf_token,
                "user": UserPublicSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )
        _set_refresh_cookie(response, refresh_token)
        return response


@method_decorator(csrf_protect, name="dispatch")
class RefreshView(APIView):
    """CSRF-protected refresh endpoint: rotates and blacklists HttpOnly refresh cookie."""

    permission_classes = [AllowAny]

    @extend_schema(request=None, responses=LoginResponseSerializer, auth=[])
    def post(self, request):
        raw_refresh = request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        try:
            user, access_token, new_refresh = refresh_access_token(
                raw_refresh_token=raw_refresh,
                request=request,
            )
        except Exception as exc:
            # Ensure stale/invalid cookie is cleared on failed refresh.
            response = self.handle_exception(exc)
            _clear_refresh_cookie(response)
            return response

        response = Response(
            {
                "access": access_token,
                "user": UserPublicSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )
        _set_refresh_cookie(response, new_refresh)
        return response


@method_decorator(csrf_protect, name="dispatch")
class LogoutView(APIView):
    """CSRF-protected authenticated logout: blacklists refresh token and clears cookie."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=MessageResponseSerializer)
    def post(self, request):
        raw_refresh = request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        logout_user(user=request.user, raw_refresh_token=raw_refresh, request=request)
        response = Response({"detail": "Logged out."}, status=status.HTTP_200_OK)
        _clear_refresh_cookie(response)
        return response


class MeView(APIView):
    """Return the currently authenticated user's profile."""

    permission_classes = [RolePermission]
    allowed_roles = tuple(UserRole.values)

    @extend_schema(responses=UserPublicSerializer)
    def get(self, request):
        return Response(UserPublicSerializer(request.user).data, status=status.HTTP_200_OK)


class ChangePasswordView(APIView):
    """Allow an authenticated user to rotate their own Argon2 password."""

    permission_classes = [RolePermission]
    allowed_roles = tuple(UserRole.values)

    @extend_schema(request=ChangePasswordSerializer, responses=MessageResponseSerializer)
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        change_own_password(
            user=request.user,
            current_password=serializer.validated_data["current_password"],
            new_password=serializer.validated_data["new_password"],
            request=request,
        )
        return Response({"detail": "Password updated."}, status=status.HTTP_200_OK)


class UserListCreateView(generics.ListCreateAPIView):
    """List users (admin/manager) or create a user (admin only)."""

    permission_classes = [RolePermission]
    allowed_roles_by_method = {
        "GET": (UserRole.ADMIN, UserRole.MANAGER),
        "HEAD": (UserRole.ADMIN, UserRole.MANAGER),
        "OPTIONS": (UserRole.ADMIN, UserRole.MANAGER),
        "POST": (UserRole.ADMIN,),
    }

    def get_serializer_class(self):
        if self.request.method == "POST":
            return UserCreateSerializer
        return UserPublicSerializer

    def get_queryset(self):
        return list_users_for_company(company_code=self.request.user.company_code)

    @extend_schema(request=UserCreateSerializer, responses={201: UserPublicSerializer})
    def post(self, request, *args, **kwargs):
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = create_user(
            actor=request.user,
            username=serializer.validated_data["username"],
            email=serializer.validated_data["email"],
            full_name=serializer.validated_data["full_name"],
            password=serializer.validated_data["password"],
            role=serializer.validated_data["role"],
            request=request,
        )
        return Response(UserPublicSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve (self, admin, manager) or update (admin only) a user within company scope."""

    permission_classes = [IsSelfOrAdminOrManager]
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return UserUpdateSerializer
        return UserPublicSerializer

    def get_queryset(self):
        return list_users_for_company(company_code=self.request.user.company_code)

    @extend_schema(request=UserUpdateSerializer, responses=UserPublicSerializer)
    def patch(self, request, *args, **kwargs):
        target_user = self.get_object()
        serializer = UserUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = update_user(
            actor=request.user,
            target_user=target_user,
            role=serializer.validated_data.get("role"),
            is_active=serializer.validated_data.get("is_active"),
            unlock=serializer.validated_data.get("unlock", False),
            full_name=serializer.validated_data.get("full_name"),
            request=request,
        )
        return Response(UserPublicSerializer(updated).data, status=status.HTTP_200_OK)


class UserUnlockView(APIView):
    """Admin-only endpoint to unlock a locked-out user account."""

    permission_classes = [RolePermission]
    allowed_roles = (UserRole.ADMIN,)

    @extend_schema(request=None, responses=UserPublicSerializer)
    def post(self, request, pk):
        target_user = generics.get_object_or_404(
            list_users_for_company(company_code=request.user.company_code),
            pk=pk,
        )
        unlocked = unlock_user(actor=request.user, target_user=target_user, request=request)
        return Response(UserPublicSerializer(unlocked).data, status=status.HTTP_200_OK)
