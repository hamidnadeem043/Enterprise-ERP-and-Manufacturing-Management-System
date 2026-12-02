"""Automated test settings (ephemeral keys if unset, PostgreSQL in CI or SQLite fallback)."""
import os
import secrets

# Generate ephemeral non-hardcoded secrets for isolated test runs when env vars are absent.
os.environ.setdefault("DJANGO_SECRET_KEY", secrets.token_urlsafe(64))
os.environ.setdefault("JWT_SIGNING_KEY", secrets.token_urlsafe(64))
os.environ.setdefault("POSTGRES_APP_PASSWORD", secrets.token_urlsafe(24))

from .base import *  # noqa: E402

DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

if not os.environ.get("POSTGRES_HOST"):
    DATABASES = {
        "default": {
            "ENGINE": "django_prometheus.db.backends.sqlite3",
            "NAME": ":memory:",
        }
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

# Allow OpenAPI schema inspection during automated contract/schema checks in tests.
SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = ["rest_framework.permissions.AllowAny"]
