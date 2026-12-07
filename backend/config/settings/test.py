"""Automated test settings.

PostgreSQL 16 is mandatory in CI (and default when POSTGRES_HOST is configured).
SQLite (:memory:) is allowed ONLY for quick local runs when USE_SQLITE_LOCAL=1
is explicitly set outside CI.
"""
import os
import secrets
import warnings

from django.core.exceptions import ImproperlyConfigured

# Generate ephemeral non-hardcoded secrets for isolated test runs when env vars are absent.
os.environ.setdefault("DJANGO_SECRET_KEY", secrets.token_urlsafe(64))
os.environ.setdefault("JWT_SIGNING_KEY", secrets.token_urlsafe(64))
os.environ.setdefault("POSTGRES_APP_PASSWORD", secrets.token_urlsafe(24))

from .base import *  # noqa: E402

DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

_is_ci = os.environ.get("CI", "").lower() == "true"
_use_sqlite_local = os.environ.get("USE_SQLITE_LOCAL") == "1"

if _use_sqlite_local and _is_ci:
    raise ImproperlyConfigured("USE_SQLITE_LOCAL=1 is forbidden in CI; PostgreSQL 16 is required.")

if _use_sqlite_local:
    warnings.warn(
        "Running quick local tests against SQLite (:memory:). "
        "PostgreSQL-specific tests require a PostgreSQL 16 instance.",
        RuntimeWarning,
        stacklevel=1,
    )
    DATABASES = {
        "default": {
            "ENGINE": "django_prometheus.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }
elif not os.environ.get("POSTGRES_HOST"):
    raise ImproperlyConfigured(
        "POSTGRES_HOST must be set for test runs, or set USE_SQLITE_LOCAL=1 for quick local runs."
    )
else:
    DATABASES["default"]["TEST"] = {
        "NAME": os.environ.get("POSTGRES_TEST_DB", "erp_test_throwaway"),
    }

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "erp-test-cache",
    }
}

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False
JWT_REFRESH_COOKIE_SECURE = False
JWT_REFRESH_COOKIE_SAMESITE = "Lax"

# Allow OpenAPI schema inspection during automated contract/schema checks in tests.
SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = ["rest_framework.permissions.AllowAny"]
