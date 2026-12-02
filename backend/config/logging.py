"""Structured JSON logging with request trace IDs and secret redaction."""
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
from typing import Any

_trace_id_ctx: ContextVar[str] = ContextVar("trace_id", default="-")

REDACTED_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "secret_key",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "cookie",
        "set-cookie",
        "jwt",
        "api_key",
        "private_key",
    }
)


def set_trace_id(trace_id: str) -> None:
    """Bind a trace ID to the current execution context."""
    _trace_id_ctx.set(trace_id)


def get_trace_id() -> str:
    """Return the active trace ID or '-' outside a request."""
    return _trace_id_ctx.get()


def redact_sensitive(value: Any) -> Any:
    """Recursively mask sensitive keys inside structured log payloads."""
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if str(k).lower() in REDACTED_KEYS else redact_sensitive(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    return value


class TraceIdFilter(logging.Filter):
    """Inject the active request trace_id onto every LogRecord."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = get_trace_id()
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Format log records as single-line JSON without leaking secrets."""

    STANDARD_ATTRS = frozenset(
        {
            "args",
            "asctime",
            "created",
            "exc_info",
            "exc_text",
            "filename",
            "funcName",
            "levelname",
            "levelno",
            "lineno",
            "module",
            "msecs",
            "message",
            "msg",
            "name",
            "pathname",
            "process",
            "processName",
            "relativeCreated",
            "stack_info",
            "thread",
            "threadName",
            "trace_id",
            "taskName",
        }
    )

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "trace_id": getattr(record, "trace_id", get_trace_id()),
            "message": record.getMessage(),
        }

        extra_fields = {
            k: v
            for k, v in record.__dict__.items()
            if k not in self.STANDARD_ATTRS and not k.startswith("_")
        }
        if extra_fields:
            payload["extra"] = redact_sensitive(extra_fields)

        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None

        return json.dumps(payload, default=str)
