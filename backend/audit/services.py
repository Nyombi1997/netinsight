"""Journalisation des actions du portail (journal d'audit immuable).

Règles : aucun mot de passe, jeton, contenu de configuration ni terme de
recherche en clair. Les détails sont limités à des métadonnées.
"""

import ipaddress
import logging

from django.conf import settings
from django.core.exceptions import PermissionDenied

from core.security import sanitize_error

from .models import AuditEvent

logger = logging.getLogger("audit")

FORBIDDEN_DETAIL_KEYS = {"password", "password1", "password2", "old_password", "new_password1",
                         "new_password2", "token", "secret", "term", "q", "query", "csrfmiddlewaretoken"}


def client_ip(request):
    """Adresse IP source : REMOTE_ADDR, ou X-Forwarded-For derrière des proxys de confiance."""
    if request is None:
        return None
    candidate = request.META.get("REMOTE_ADDR", "")
    proxies = settings.AUDIT_TRUSTED_PROXY_COUNT
    if proxies > 0:
        forwarded = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if len(forwarded) >= proxies:
            candidate = forwarded[-proxies]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _clean_value(value, depth=0):
    if isinstance(value, str):
        return sanitize_error(value, max_length=300)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if depth < 3 and isinstance(value, dict):
        return _clean_details(value, depth + 1)
    if depth < 3 and isinstance(value, (list, tuple, set)):
        return [_clean_value(v, depth + 1) for v in list(value)[:50]]
    return "[détail omis]"


def _clean_details(details, depth=0):
    clean = {}
    for key, value in (details or {}).items():
        key = str(key)
        sensitive = ("password", "secret", "token", "authorization", "cookie", "api_key", "private_key", "query")
        if key.lower() in FORBIDDEN_DETAIL_KEYS or any(word in key.lower() for word in sensitive):
            continue
        clean[key] = _clean_value(value, depth)
    return clean


def log_event(action, request=None, user=None, username="", outcome=AuditEvent.Outcome.SUCCESS,
              obj=None, object_type="", object_id="", object_repr="", message="", details=None):
    """Ajoute un événement au journal. Ne lève jamais d'exception vers l'appelant."""
    from accounts.roles import role_of

    try:
        if user is None and request is not None and getattr(request, "user", None) is not None \
                and request.user.is_authenticated:
            user = request.user
        if obj is not None:
            object_type = object_type or obj._meta.model_name
            object_id = object_id or str(obj.pk)
            object_repr = object_repr or str(obj)[:255]
        return AuditEvent.objects.create(
            action=action,
            outcome=outcome,
            user=user if user is not None and getattr(user, "pk", None) else None,
            username=(username or (user.get_username() if user is not None and user.pk else ""))[:150],
            role=(role_of(user) or "") if user is not None and getattr(user, "pk", None) else "",
            ip_address=client_ip(request),
            user_agent="",
            object_type=object_type[:50],
            object_id=str(object_id)[:64],
            object_repr=sanitize_error(object_repr, max_length=255) if object_repr else "",
            message=sanitize_error(message, max_length=500) if message else "",
            details=_clean_details(details),
        )
    except Exception as exc:  # pragma: no cover - le journal ne doit pas casser une page
        logger.error("Écriture du journal d'audit impossible (%s).", exc.__class__.__name__)
        return None


def require_audit(action, **kwargs):
    """Refuser une opération sensible si sa trace ne peut être conservée."""
    if log_event(action, **kwargs) is None:
        raise PermissionDenied("Journal indisponible. Opération refusée.")
