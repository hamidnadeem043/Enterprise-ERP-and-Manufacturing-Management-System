"""Production settings: strict HTTPS, HSTS, Secure cookies, and secret validation."""
from django.core.exceptions import ImproperlyConfigured

from .base import *

DEBUG = False

if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS must list explicit hostnames in production (wildcards forbidden)."
    )

for _secret_name, _secret_val in (
    ("DJANGO_SECRET_KEY", SECRET_KEY),
    ("JWT_SIGNING_KEY", JWT_SIGNING_KEY),
    ("POSTGRES_APP_PASSWORD", DATABASES["default"]["PASSWORD"]),
):
    if _secret_val.startswith("CHANGE_ME_") or len(_secret_val) < 16:
        raise ImproperlyConfigured(
            f"Production secret '{_secret_name}' must be replaced with a strong random value."
        )

if not METRICS_AUTH_TOKEN or METRICS_AUTH_TOKEN.startswith("CHANGE_ME_"):
    raise ImproperlyConfigured(
        "METRICS_AUTH_TOKEN must be configured with a strong secret in production."
    )

# TLS terminated by reverse proxy; enforce HTTPS-only behavior in Django.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
# Keep internal-network container health probes and Prometheus scrapes working on HTTP.
SECURE_REDIRECT_EXEMPT = [r"^health$", r"^metrics$"]
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SAMESITE = "Strict"
CSRF_COOKIE_SAMESITE = "Strict"
JWT_REFRESH_COOKIE_SECURE = True
JWT_REFRESH_COOKIE_HTTPONLY = True
JWT_REFRESH_COOKIE_SAMESITE = "Strict"

SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = ["rest_framework.permissions.IsAdminUser"]
