"""HTTP middleware for request trace IDs, structured request logging, and security headers."""
import logging
import re
import time
import uuid

from django.conf import settings
from django.http import HttpRequest, HttpResponse

from config.logging import set_trace_id

request_logger = logging.getLogger("erp.request")
_SAFE_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9\-_]{8,64}$")


class TraceIdMiddleware:
    """Attach a validated or generated X-Trace-Id to every request/response and log summary."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        incoming_id = request.headers.get("X-Trace-Id", "")
        trace_id = incoming_id if _SAFE_TRACE_ID_RE.match(incoming_id) else uuid.uuid4().hex
        request.trace_id = trace_id
        set_trace_id(trace_id)

        start = time.monotonic()
        try:
            response = self.get_response(request)
        finally:
            duration_ms = round((time.monotonic() - start) * 1000, 2)
            user_id = getattr(getattr(request, "user", None), "id", None)
            request_logger.info(
                "http_request",
                extra={
                    "method": request.method,
                    "path": request.path,
                    "user_id": user_id,
                    "duration_ms": duration_ms,
                },
            )
            set_trace_id("-")

        response["X-Trace-Id"] = trace_id
        return response


class SecurityHeadersMiddleware:
    """Enforce strict Content-Security-Policy and defense-in-depth headers."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)

        csp = getattr(
            settings,
            "CONTENT_SECURITY_POLICY",
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        response.setdefault("Content-Security-Policy", csp)
        response.setdefault(
            "Permissions-Policy",
            "geolocation=(), microphone=(), camera=(), payment=()",
        )

        if request.path.startswith("/api/"):
            response.setdefault("Cache-Control", "no-store")
            response.setdefault("Pragma", "no-cache")

        return response
