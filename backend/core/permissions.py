"""Contrôles d'accès côté serveur et périmètre (sites/régions) des comptes."""

from functools import wraps

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.db.models import Q


def require_perm(*perms):
    """Vue réservée aux comptes disposant de toutes les permissions (403 sinon)."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated or not request.user.has_perms(perms):
                from audit.models import AuditEvent
                from audit.services import log_event

                log_event(AuditEvent.Action.ACCESS_DENIED, request=request,
                          outcome=AuditEvent.Outcome.FAILURE,
                          message=f"Accès refusé : {request.path[:200]}",
                          details={"permissions": list(perms)})
                raise PermissionDenied
            return view(request, *args, **kwargs)

        wrapper.required_perms = perms
        return wrapper

    return decorator


def user_scope(user):
    """(régions, sites) autorisés ; deux ensembles vides = tout le parc."""
    if user.is_superuser:
        return set(), set()
    cached = getattr(user, "_portal_scope", None)
    if cached is not None:
        return cached
    try:
        profile = user.portal_profile
    except ObjectDoesNotExist:
        profile = None
    if profile is None:
        scope = (set(), set())
    else:
        scope = (set(profile.allowed_regions.values_list("pk", flat=True)),
                 set(profile.allowed_sites.values_list("pk", flat=True)))
    user._portal_scope = scope
    return scope


def scope_queryset(queryset, user, prefix=""):
    """Restreint un queryset au périmètre du compte (prefix : chemin vers Device)."""
    regions, sites = user_scope(user)
    if not regions and not sites:
        return queryset
    path = f"{prefix}__" if prefix else ""
    condition = Q()
    if sites:
        condition |= Q(**{f"{path}site__in": sites})
    if regions:
        condition |= Q(**{f"{path}site__region__in": regions})
    return queryset.filter(condition)


def device_in_scope(user, device):
    regions, sites = user_scope(user)
    if not regions and not sites:
        return True
    return (device.site_id in sites) or (device.site_id is not None and device.site.region_id in regions)
