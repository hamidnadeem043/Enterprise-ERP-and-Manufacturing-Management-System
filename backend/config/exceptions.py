"""Centralized API exception handling with consistent envelope and zero internal leakage."""
import logging

from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.db import DatabaseError, InterfaceError
from django.http import Http404, JsonResponse
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from config.logging import get_trace_id

logger = logging.getLogger("erp.errors")


def _build_error_payload(code: str, message: str, details=None) -> dict:
    payload = {
        "error": {
            "code": code,
            "message": message,
            "trace_id": get_trace_id(),
        }
    }
    if details is not None:
        payload["error"]["details"] = details
    return payload


def custom_exception_handler(exc: Exception, context: dict):
    """Return a uniform, safe JSON error envelope without stack traces or SQL errors."""
    if isinstance(exc, (DatabaseError, InterfaceError)):
        logger.error(
            "Database unavailable during API request: %s",
            type(exc).__name__,
            exc_info=True,
        )
        return Response(
            _build_error_payload(
                "database_unavailable",
                "Database service is temporarily unavailable. Please retry.",
            ),
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if isinstance(exc, DjangoValidationError):
        details = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        return Response(
            _build_error_payload("validation_error", "Input validation failed.", details),
            status=status.HTTP_400_BAD_REQUEST,
        )

    if isinstance(exc, Http404):
        return Response(
            _build_error_payload("not_found", "The requested resource was not found."),
            status=status.HTTP_404_NOT_FOUND,
        )

    if isinstance(exc, PermissionDenied):
        return Response(
            _build_error_payload(
                "permission_denied",
                "You do not have permission to perform this action.",
            ),
            status=status.HTTP_403_FORBIDDEN,
        )

    response = drf_exception_handler(exc, context)
    if response is not None:
        code = getattr(exc, "default_code", "api_error")
        if isinstance(exc, APIException) and hasattr(exc, "get_codes"):
            raw_codes = exc.get_codes()
            if isinstance(raw_codes, str):
                code = raw_codes

        if response.status_code >= 500:
            logger.error("Unhandled APIException %s", type(exc).__name__, exc_info=True)
            return Response(
                _build_error_payload("internal_error", "An unexpected internal error occurred."),
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        message = "Request could not be processed."
        details = None
        if isinstance(response.data, dict) and "detail" in response.data:
            message = str(response.data["detail"])
        elif isinstance(response.data, dict) and "message" in response.data:
            message = str(response.data["message"])
            details = response.data
        else:
            details = response.data
            if response.status_code == status.HTTP_400_BAD_REQUEST:
                code = "validation_error"
                message = "Input validation failed."

        return Response(
            _build_error_payload(code, message, details),
            status=response.status_code,
        )

    logger.error("Unhandled server exception %s", type(exc).__name__, exc_info=True)
    return Response(
        _build_error_payload("internal_error", "An unexpected internal error occurred."),
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def json_404_handler(request, exception=None):
    """Consistent JSON 404 for non-DRF routes."""
    return JsonResponse(
        _build_error_payload("not_found", "The requested endpoint was not found."),
        status=status.HTTP_404_NOT_FOUND,
    )


def json_500_handler(request):
    """Consistent JSON 500 for non-DRF routes without leaking internals."""
    return JsonResponse(
        _build_error_payload("internal_error", "An unexpected internal error occurred."),
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
