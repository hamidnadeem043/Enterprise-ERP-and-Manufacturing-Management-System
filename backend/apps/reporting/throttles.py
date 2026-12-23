"""Rate limiting for authenticated workspace search endpoint."""
from rest_framework.settings import api_settings
from rest_framework.throttling import SimpleRateThrottle


class SearchRateThrottle(SimpleRateThrottle):
    """Per-user rate limit on global search queries."""

    scope = "search"

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = str(request.user.id)
        else:
            ident = self.get_ident(request)
        if not ident:
            return None
        return self.cache_format % {"scope": self.scope, "ident": ident}
