"""Thin read-only DRF views for Dashboard KPIs and Global Search."""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import RolePermission
from apps.accounts.roles import UserRole
from apps.reporting.selectors import build_dashboard_summary, search_workspace
from apps.reporting.serializers import (
    DashboardSummarySerializer,
    GlobalSearchQuerySerializer,
    GlobalSearchResponseSerializer,
)
from apps.reporting.throttles import SearchRateThrottle


class DashboardView(APIView):
    """Role-scoped operational dashboard KPIs, pipeline counts, and attention items."""

    permission_classes = [RolePermission]
    allowed_roles = tuple(UserRole.values)

    @extend_schema(responses=DashboardSummarySerializer)
    def get(self, request):
        summary = build_dashboard_summary(user=request.user)
        return Response(DashboardSummarySerializer(summary).data, status=status.HTTP_200_OK)


class GlobalSearchView(APIView):
    """Throttled, RBAC-scoped workspace search across allowed ERP documents."""

    permission_classes = [RolePermission]
    allowed_roles = tuple(UserRole.values)
    throttle_classes = [SearchRateThrottle]

    @extend_schema(
        parameters=[GlobalSearchQuerySerializer],
        responses=GlobalSearchResponseSerializer,
    )
    def get(self, request):
        query_serializer = GlobalSearchQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        results = search_workspace(
            user=request.user,
            query=query_serializer.validated_data["q"],
        )
        return Response(
            GlobalSearchResponseSerializer(results).data,
            status=status.HTTP_200_OK,
        )
