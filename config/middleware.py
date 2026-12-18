class SecurityHeadersMiddleware:
    """Adds headers Django doesn't set by default (OWASP secure-headers baseline)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        return response


class HealthCheckMiddleware:
    """Answers the platform's health probe at /healthz before host validation and the HTTPS redirect.

    Load balancers probe over plain HTTP with an internal Host header, which ALLOWED_HOSTS and
    SECURE_SSL_REDIRECT would otherwise reject. Must be first in MIDDLEWARE.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info == "/healthz":
            from core.views import healthz

            return healthz(request)
        return self.get_response(request)
