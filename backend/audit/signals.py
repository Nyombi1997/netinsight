"""Connexions au portail : réussites, échecs, déconnexions et verrouillages."""

import re

from axes.signals import user_locked_out
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .models import AuditEvent
from .services import log_event

_USERNAME_RE = re.compile(r"^[\w.@+-]{1,150}$")


def attempted_username(value):
    """Identifiant saisi lors d'un échec.

    Un identifiant inexistant n'est pas conservé en clair (il peut s'agir
    d'un mot de passe saisi dans le mauvais champ).
    """
    value = (value or "").strip()
    if not value:
        return "(vide)"
    if _USERNAME_RE.match(value) and get_user_model().objects.filter(username=value).exists():
        return value
    return "(inconnu)"


@receiver(user_logged_in, dispatch_uid="audit.login")
def on_login(sender, request, user, **kwargs):
    log_event(AuditEvent.Action.LOGIN_SUCCESS, request=request, user=user)


@receiver(user_logged_out, dispatch_uid="audit.logout")
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        log_event(AuditEvent.Action.LOGOUT, request=request, user=user)


@receiver(user_login_failed, dispatch_uid="audit.login_failed")
def on_login_failed(sender, credentials, request=None, **kwargs):
    name = attempted_username((credentials or {}).get("username"))
    user = get_user_model().objects.filter(username=name).first()
    log_event(AuditEvent.Action.LOGIN_FAILURE, request=request, user=user, username=name,
              outcome=AuditEvent.Outcome.FAILURE)


@receiver(user_locked_out, dispatch_uid="audit.lockout")
def on_lockout(sender, request=None, username=None, ip_address=None, **kwargs):
    name = attempted_username(username)
    user = get_user_model().objects.filter(username=name).first()
    log_event(AuditEvent.Action.LOCKOUT, request=request, user=user, username=name,
              outcome=AuditEvent.Outcome.FAILURE,
              message="Compte verrouillé temporairement après échecs répétés.")
