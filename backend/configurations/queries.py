"""Requêtes partagées sur les changements (versions rattachées aux équipements)."""

from django.db.models import F, Q
from django.db.models.functions import ExtractHour, ExtractIsoWeekDay, ExtractMinute
from django.utils import timezone

from core.listing import int_param
from core.models import PortalSetting
from core.permissions import scope_queryset

from .models import ConfigVersion

REVIEW_FILTERS = [
    ("to_justify", "À justifier"),
    ("pending", "En attente de validation"),
    ("validated", "Validé"),
    ("rejected", "Rejeté"),
    ("out_of_window", "Hors fenêtre"),
    ("not_applicable", "Non applicable"),
]
ATTRIBUTION_FILTERS = [
    ("equipment", "Dernier commit équipement identifié"),
    ("conflict", "Conflit"),
    ("confirmed", "Confirmée"),
    ("correlated", "Corrélée"),
    ("to_verify", "À vérifier"),
    ("none", "Sans attribution"),
]


def change_queryset(user):
    queryset = ConfigVersion.objects.filter(commit__is_reachable=True, device__isnull=False)
    return scope_queryset(queryset, user, prefix="device").select_related(
        "device", "device__site", "device__site__region", "device__device_type",
        "device__device_type__manufacturer", "commit", "config_file", "attribution",
        "attribution__operator", "observation", "review",
    )


def working_condition(prefix, setting):
    days = [d + 1 for d in setting.days]  # ISO : lundi = 1
    start = setting.working_hours_start.hour * 60 + setting.working_hours_start.minute
    end = setting.working_hours_end.hour * 60 + setting.working_hours_end.minute
    return Q(**{f"{prefix}_wd__in": days, f"{prefix}_mod__gte": start, f"{prefix}_mod__lt": end})


def annotate_local_time(queryset, field, prefix):
    tz = timezone.get_current_timezone()
    return queryset.annotate(**{
        f"{prefix}_wd": ExtractIsoWeekDay(field, tzinfo=tz),
        f"{prefix}_h": ExtractHour(field, tzinfo=tz),
        f"{prefix}_mi": ExtractMinute(field, tzinfo=tz),
    }).annotate(**{f"{prefix}_mod": F(f"{prefix}_h") * 60 + F(f"{prefix}_mi")})


def filter_changes(queryset, params, period=None):
    if period is not None:
        queryset = period.filter(queryset, "committed_at")
    device = int_param(params, "equipement")
    if device:
        queryset = queryset.filter(device_id=device)
    text = (params.get("q") or "").strip()[:100]
    if text:
        queryset = queryset.filter(
            Q(device__name__icontains=text) | Q(device__primary_ip__startswith=text)
            | Q(commit__hash__startswith=text.lower()) | Q(review__ticket_reference__icontains=text))
    for param, field in (("site", "device__site_id"), ("region", "device__site__region_id"),
                         ("constructeur", "device__device_type__manufacturer_id"),
                         ("modele", "device__device_type_id"), ("intervenant", "attribution__operator_id")):
        value = int_param(params, param)
        if value:
            queryset = queryset.filter(**{field: value})
    if params.get("sans_ticket") == "1":
        queryset = queryset.filter(Q(review__isnull=True) | Q(review__ticket_reference=""))
    if params.get("actifs") == "1":
        queryset = queryset.filter(attribution__level="confirmed", attribution__operator__isnull=False)
    review = params.get("justification")
    if review == "to_justify":
        queryset = queryset.filter(Q(review__isnull=True) | Q(review__status="to_justify"))
    elif review in dict(REVIEW_FILTERS):
        queryset = queryset.filter(review__status=review)
    source = params.get("source")
    if source in ("junos", "cisco", "syslog", "radius", "tacacs", "other"):
        queryset = queryset.filter(attribution__source_kind=source)
    attribution = params.get("attribution")
    if attribution == "none" or params.get("sans_attribution") == "1":
        queryset = queryset.filter(Q(attribution__isnull=True) | Q(attribution__level="unidentified"))
    elif attribution in dict(ATTRIBUTION_FILTERS):
        queryset = queryset.filter(attribution__level=attribution)
    change_type = params.get("type")
    if change_type in dict(ConfigVersion.ChangeType.choices):
        queryset = queryset.filter(change_type=change_type)
    hour = int_param(params, "heure")
    if hour is not None and 0 <= hour <= 23:
        queryset = annotate_local_time(queryset, "committed_at", "det").filter(det_h=hour)
    off = params.get("hors_horaires")
    if off in ("detection", "intervention"):
        setting = PortalSetting.load()
        if off == "detection":
            if hour is None or not 0 <= hour <= 23:
                queryset = annotate_local_time(queryset, "committed_at", "det")
            queryset = queryset.exclude(working_condition("det", setting))
        else:
            queryset = annotate_local_time(queryset.filter(attribution__level="confirmed", attribution__intervention_at__isnull=False),
                                           "attribution__intervention_at", "itv")
            queryset = queryset.exclude(working_condition("itv", setting))
    return queryset
