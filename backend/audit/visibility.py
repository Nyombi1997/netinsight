"""Périmètre commun du sélecteur, de l’annuaire et des fiches."""
from django.db.models import Q

from core.permissions import scope_queryset, user_scope
from devices.models import Device
from .models import Operator


def visible_operators(user):
    if not user.has_perm("audit.view_operator"):
        return Operator.objects.none()
    if not any(user_scope(user)):
        return Operator.objects.all()
    devices = scope_queryset(Device.objects.all(), user)
    return Operator.objects.filter(
        Q(attributions__version__device__in=devices, attributions__version__commit__is_reachable=True)
        | Q(accounts__events__device__in=devices)
    ).distinct()
