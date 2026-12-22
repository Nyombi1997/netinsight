"""En-têtes de sécurité complémentaires."""

from django.contrib.sessions.middleware import SessionMiddleware
from django.utils.cache import patch_vary_headers

from .assets import request_assets


class PortalSessionMiddleware(SessionMiddleware):
    """Le polling ne constitue pas une activité de l'utilisateur."""

    def process_response(self, request, response):
        match = getattr(request, "resolver_match", None)
        if (match and match.view_name in {"dashboard_data", "core:notifications"}
                and request.method == "GET" and not request.session.modified):
            patch_vary_headers(response, ("Cookie",))
            response["Cache-Control"] = "private, no-store"
            return response
        return super().process_response(request, response)


CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    # Les largeurs des barres de progression utilisent des attributs style.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


class SecurityHeadersMiddleware:
    """Politique de sécurité du contenu pour l'interface (hors Django Admin)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = request_assets.set({})
        try:
            response = self.get_response(request)
        finally:
            request_assets.reset(token)
        response["Cache-Control"] = "private, no-store"
        if not request.path.startswith("/admin/"):
            response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        return response


class ProxyBoundary:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings

        if request.META.get("REMOTE_ADDR") not in settings.TRUSTED_PROXY_IPS:
            for key in ("HTTP_X_FORWARDED_FOR", "HTTP_X_FORWARDED_PROTO", "HTTP_X_FORWARDED_HOST"):
                request.META.pop(key, None)
        return self.get_response(request)
