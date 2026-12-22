"""Justification des changements : statuts, transitions et contrôles.

- un ingénieur (justify_change) déclare une justification : le changement
  passe « En attente de validation » ;
- un validateur (validate_change) décide : Validé, Rejeté, Hors fenêtre
  ou Non applicable ; il ne peut pas valider sa propre déclaration ;
- un changement rejeté peut être justifié de nouveau ; une décision peut
  être rouverte (retour « À justifier ») par un validateur ;
- chaque transition est historisée (ChangeReviewTransition) et journalisée.
"""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.worktime import WorkingHours

from .models import AuditEvent, ChangeReview, ChangeReviewTransition, MaintenanceWindow
from .services import require_audit

S = ChangeReview.Status
DECISIONS = (S.VALIDATED, S.REJECTED, S.OUT_OF_WINDOW, S.NOT_APPLICABLE)
JUSTIFIABLE = (S.TO_JUSTIFY, S.REJECTED, S.PENDING)


class ReviewError(Exception):
    pass


def current_status(review):
    return review.status if review else S.TO_JUSTIFY


def allowed_actions(user, review):
    status = current_status(review)
    own = bool(review and review.declared_by_id and review.declared_by_id == user.pk)
    can_validate = user.has_perm("audit.validate_change")
    return {
        "can_justify": user.has_perm("audit.justify_change") and status in JUSTIFIABLE,
        "can_decide": can_validate and status == S.PENDING and not own,
        "can_dismiss": can_validate and status == S.TO_JUSTIFY,
        "can_reopen": can_validate and status in DECISIONS,
        "own_declaration": own,
        "status": status,
    }


def _transition(review, old, new, user, comment, request):
    ChangeReviewTransition.objects.create(review=review, from_status=old, to_status=new, user=user,
                                          username=user.get_username() if user else "", comment=comment[:500])


def justify(version, user, ticket, description, planned_at=None, request=None):
    ticket = (ticket or "").strip()[:64]
    description = (description or "").strip()[:2000]
    if not ticket and not description:
        raise ReviewError("Indiquez une référence de ticket ou une description de l'intervention.")
    if not user.has_perm("audit.justify_change"):
        raise ReviewError("Votre profil ne permet pas de justifier un changement.")
    with transaction.atomic():
        review, _ = ChangeReview.objects.select_for_update().get_or_create(version=version)
        old = review.status
        if old not in JUSTIFIABLE:
            raise ReviewError("Ce changement a déjà fait l'objet d'une décision.")
        review.ticket_reference = ticket
        review.ticket_system = "manual"
        review.description = description
        review.planned_at = planned_at
        review.declared_by = user
        review.declared_by_name = user.get_full_name() or user.get_username()
        review.declared_at = timezone.now()
        review.status = S.PENDING
        review.decided_by = None
        review.decided_by_name = ""
        review.decided_at = None
        review.decision_comment = ""
        review.save()
        _transition(review, old, S.PENDING, user, f"Ticket {ticket}" if ticket else "Justification déclarée",
                    request)
        require_audit(AuditEvent.Action.JUSTIFICATION, request=request, user=user, obj=version.device,
                  object_repr=f"{version.device} @ {version.commit.hash[:10]}",
                  details={"version": version.pk, "ticket": ticket, "statut": S.PENDING})
    return review


def decide(version, user, status, comment="", request=None):
    if status not in DECISIONS and status != S.TO_JUSTIFY:
        raise ReviewError("Décision inconnue.")
    if not user.has_perm("audit.validate_change"):
        raise ReviewError("Votre profil ne permet pas de valider une justification.")
    comment = (comment or "").strip()[:500]
    with transaction.atomic():
        review, _ = ChangeReview.objects.select_for_update().get_or_create(version=version)
        old = review.status
        actions = allowed_actions(user, review)
        if status == S.TO_JUSTIFY:
            if not actions["can_reopen"]:
                raise ReviewError("Seule une décision existante peut être rouverte.")
        elif old == S.PENDING:
            if actions["own_declaration"]:
                raise ReviewError("Vous ne pouvez pas valider votre propre justification.")
        elif old == S.TO_JUSTIFY and status == S.NOT_APPLICABLE:
            pass
        else:
            raise ReviewError("Cette décision n'est pas possible dans l'état actuel du changement.")
        if status == S.REJECTED and not comment:
            raise ReviewError("Un commentaire est obligatoire pour rejeter une justification.")
        review.status = status
        review.decided_by = user if status != S.TO_JUSTIFY else None
        review.decided_by_name = (user.get_full_name() or user.get_username()) if status != S.TO_JUSTIFY else ""
        review.decided_at = timezone.now() if status != S.TO_JUSTIFY else None
        review.decision_comment = comment
        review.save()
        _transition(review, old, status, user, comment, request)
        require_audit(AuditEvent.Action.REVIEW_DECISION, request=request, user=user, obj=version.device,
                  object_repr=f"{version.device} @ {version.commit.hash[:10]}",
                  details={"version": version.pk, "avant": old, "apres": status})
    return review


def windows_for(device):
    if device is None:
        return MaintenanceWindow.objects.none()
    condition = Q(site__isnull=True, region__isnull=True)
    if device.site_id:
        condition |= Q(site_id=device.site_id)
        if device.site.region_id:
            condition |= Q(region_id=device.site.region_id, site__isnull=True)
    return MaintenanceWindow.objects.filter(condition, is_active=True)


def window_status(version):
    """Position du changement par rapport aux fenêtres de maintenance applicables.

    Distingue la détection (date du commit Oxidized) de l'intervention
    réelle (connue uniquement par une attribution avec heure).
    """
    windows = list(windows_for(version.device).select_related("site", "region"))
    attribution = getattr(version, "attribution", None) if hasattr(version, "attribution") else None
    intervention_at = attribution.intervention_at if attribution else None
    if not windows:
        return {"configured": False, "windows": [], "detected_inside": None, "intervention_inside": None,
                "intervention_at": intervention_at}
    detected = any(w.covers(version.committed_at) for w in windows)
    intervention = any(w.covers(intervention_at) for w in windows) if intervention_at else None
    return {"configured": True, "windows": windows, "detected_inside": detected,
            "intervention_inside": intervention, "intervention_at": intervention_at,
            "off_hours": WorkingHours().is_off_hours(version.committed_at)}
