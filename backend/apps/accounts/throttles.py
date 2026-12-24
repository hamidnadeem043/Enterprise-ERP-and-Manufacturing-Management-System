"""Rate limiting classes for authentication endpoints."""
from rest_framework.settings import api_settings
from rest_framework.throttling import SimpleRateThrottle


class LoginRateThrottle(SimpleRateThrottle):
    """Per-(IP, target-username) rate limit on login attempts (paired with global anon throttle)."""

    scope = "login"

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        if not ident:
            return None
        username = ""
        if hasattr(request, "data") and isinstance(request.data, dict):
            username = str(request.data.get("username") or "").strip().lower()
        key_ident = f"{ident}:{username}" if username else ident
        return self.cache_format % {"scope": self.scope, "ident": key_ident}


class SessionRateThrottle(SimpleRateThrottle):
    """IP-based rate limit for anonymous boot session checks."""

    scope = "session"

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        if not ident:
            return None
        return self.cache_format % {"scope": self.scope, "ident": ident}
