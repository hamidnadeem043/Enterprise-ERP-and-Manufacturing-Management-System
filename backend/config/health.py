"""Health check and protected Prometheus metrics views."""
import hmac
import logging

from django.conf import settings
from django.db import DatabaseError, connections
from django.http import HttpRequest, HttpResponse, JsonResponse
from django_prometheus.exports import ExportToDjangoView

from config.metrics import update_correctness_gauges

logger = logging.getLogger("erp.health")


def health_check(request: HttpRequest) -> JsonResponse:
    """Liveness and database readiness probe without leaking internal errors."""
    if request.method != "GET":
        return JsonResponse(
            {"error": {"code": "method_not_allowed", "message": "Method not allowed."}},
            status=405,
        )

    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        logger.error("Database readiness check failed", exc_info=True)
        return JsonResponse(
            {"status": "degraded", "database": "unavailable"},
            status=503,
        )

    return JsonResponse({"status": "ok", "database": "ok"}, status=200)


def metrics_view(request: HttpRequest) -> HttpResponse:
    """Expose Prometheus metrics, requiring bearer token when METRICS_AUTH_TOKEN is configured."""
    expected_token = getattr(settings, "METRICS_AUTH_TOKEN", "")
    if expected_token:
        auth_header = request.headers.get("Authorization", "")
        prefix = "Bearer "
        if not auth_header.startswith(prefix):
            return JsonResponse(
                {"error": {"code": "unauthorized", "message": "Authentication required."}},
                status=401,
            )
        provided_token = auth_header[len(prefix):]
        if not hmac.compare_digest(provided_token.encode("utf-8"), expected_token.encode("utf-8")):
            return JsonResponse(
                {"error": {"code": "forbidden", "message": "Invalid metrics token."}},
                status=403,
            )

    update_correctness_gauges()
    return ExportToDjangoView(request)
