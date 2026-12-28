"""Contexte commun des gabarits : identité, navigation, profil, mode démonstration."""

from django.conf import settings
from django.utils.functional import SimpleLazyObject

from core.environment import is_production


def _demo_active():
    if settings.DEMO_MODE and not is_production():
        return True
    from integrations.models import SyncRun

    last = SyncRun.objects.order_by("-started_at").only("is_demo").first()
    return bool(last and last.is_demo)


def active_section(request):
    match = getattr(request, "resolver_match", None)
    if match is None:
        return ""
    namespace, name = match.namespace, match.url_name or ""
    if name == "capacities":
        return name
    if name == "dashboard":
        return "dashboard"
    if namespace == "devices":
        return "backups" if name == "backups" else "devices"
    if namespace == "configurations":
        return "devices" if name == "services" else "changes"
    if namespace == "audit":
        return "operators" if name.startswith(("operator", "source", "network")) else "audit"
    if namespace == "core" and name == "settings":
        return "settings"
    if namespace in ("accounts", "integrations", "core") and name not in ("profile", "password_change", "search"):
        return "administration"
    return ""


def portal(request):
    context = {
        "portal_name": settings.PORTAL_NAME,
        "portal_publisher": settings.PORTAL_PUBLISHER,
        "portal_version": settings.PORTAL_VERSION,
        "demo_active": SimpleLazyObject(_demo_active),
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        from accounts.roles import role_of

        from .navigation import build_navigation

        context["nav_sections"] = SimpleLazyObject(lambda: build_navigation(user, active_section(request)))
        context["user_role"] = role_of(user) or "Aucun profil"
    return context
