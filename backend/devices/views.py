"""Inventaire, fiche équipement, sauvegardes, anomalies et analyse par zone."""

import csv
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Q
from django.db.models.functions import TruncMonth
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from audit.models import AuditEvent, ChangeAttribution, DeviceAccessEvent, LogSource
from audit.services import log_event, require_audit
from configurations.models import ConfigVersion
from configurations.queries import change_queryset
from core.listing import PAGE_SIZES, apply_sort, int_param, paginate
from core.permissions import device_in_scope, require_perm, scope_queryset, user_scope
from dashboard.charts import bar, stacked, visible_specs
from dashboard.metrics import DeviceFilters
from integrations.models import CollectionResult, OxidizedNode, SyncAnomaly

from .models import Device, DeviceType, Manufacturer, Region, Site

DEVICE_SORTS = {
    "nom": "name", "ip": "primary_ip", "region": "site__region__name", "site": "site__name",
    "constructeur": "device_type__manufacturer__name", "modele": "device_type__model", "role": "role",
    "statut": "status", "tentative": "last_attempt_at", "sauvegarde": "last_success_at",
    "modification": "last_change_at", "versions": "version_count",
}

COLUMNS = [
    ("ip", "Adresse IP"), ("region", "Région"), ("site", "Site"), ("constructeur", "Constructeur"),
    ("modele", "Modèle"), ("role", "Rôle"), ("statut", "Statut de supervision"),
    ("tentative", "Dernière tentative"), ("sauvegarde", "Dernière sauvegarde réussie"),
    ("modification", "Dernière modification"), ("versions", "Versions"),
]


def device_queryset(user, params):
    qs = scope_queryset(Device.objects.all(), user).select_related(
        "site", "site__region", "device_type", "device_type__manufacturer")
    if params.get("archives") != "1" and params.get("statut") != Device.Status.ARCHIVED:
        qs = qs.exclude(status=Device.Status.ARCHIVED)
    text = (params.get("q") or "").strip()[:100]
    if text:
        qs = qs.filter(Q(name__icontains=text) | Q(serial__icontains=text)
                       | Q(primary_ip__startswith=text) | Q(collection_ip__startswith=text))
    for param, field in (("region", "site__region_id"), ("site", "site_id"),
                         ("constructeur", "device_type__manufacturer_id"), ("modele", "device_type_id"),
                         ("equipement", "pk")):
        value = int_param(params, param)
        if value:
            qs = qs.filter(**{field: value})
    if params.get("role"):
        qs = qs.filter(role=params["role"][:100])
    if params.get("statut") in Device.Status.values:
        qs = qs.filter(status=params["statut"])
    if params.get("collecte") in Device.CollectionStatus.values:
        qs = qs.filter(collection_status=params["collecte"])
    if params.get("supervision") == "oui":
        qs = qs.filter(in_oxidized=True)
    elif params.get("supervision") == "non":
        qs = qs.filter(in_oxidized=False, netbox_id__isnull=False)
    if params.get("jamais_sauvegarde") == "1":
        qs = qs.filter(in_oxidized=True, last_success_at__isnull=True)
    return qs


def _filter_choices(user):
    devices = scope_queryset(Device.objects.all(), user)
    return {
        "regions": Region.objects.filter(sites__devices__in=devices).distinct().order_by("name"),
        "sites": Site.objects.filter(devices__in=devices).distinct().order_by("name"),
        "manufacturers": Manufacturer.objects.order_by("name"),
        "device_types": DeviceType.objects.select_related("manufacturer").order_by("model"),
        "roles": devices.exclude(role="").values_list("role", flat=True).distinct().order_by("role"),
        "statuses": Device.Status.choices,
        "collection_statuses": Device.CollectionStatus.choices,
    }


@require_perm("devices.view_device")
def device_list(request):
    qs, sort = apply_sort(request, device_queryset(request.user, request.GET), DEVICE_SORTS, "nom")
    page = paginate(request, qs)
    return render(request, "devices/list.html", {
        "page_obj": page, "sort": sort, "columns": COLUMNS, "page_sizes": PAGE_SIZES,
        "can_export": request.user.has_perm("devices.export_devices"),
        **_filter_choices(request.user),
    })


def _csv_safe(value):
    text = "" if value is None else str(value)
    # Protection contre l'injection de formules dans les tableurs.
    return "'" + text if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")) else text


@require_perm("devices.view_device", "devices.export_devices")
def device_export(request):
    qs, _ = apply_sort(request, device_queryset(request.user, request.GET), DEVICE_SORTS, "nom")
    tz = timezone.get_current_timezone()
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    response["Content-Disposition"] = f'attachment; filename="netinsight-equipements-{stamp}.csv"'
    response["Cache-Control"] = "no-store"
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Nom", "Identifiant NetBox", "Adresse IP", "Adresse de collecte", "Région", "Site",
                     "Constructeur", "Modèle", "Rôle", "Statut", "Dernière tentative",
                     "Dernière sauvegarde réussie", "Dernière modification", "Versions"])

    def fmt(moment):
        return moment.astimezone(tz).strftime("%d/%m/%Y %H:%M:%S") if moment else ""

    count = 0
    for d in qs.iterator(chunk_size=500):
        count += 1
        writer.writerow([_csv_safe(x) for x in (
            d.name, d.netbox_id or "", d.primary_ip or "", d.collection_ip or "",
            d.site.region.name if d.site and d.site.region else "", d.site.name if d.site else "",
            d.device_type.manufacturer.name if d.device_type and d.device_type.manufacturer else "",
            d.device_type.model if d.device_type else "", d.role, d.get_status_display(),
            fmt(d.last_attempt_at), fmt(d.last_success_at), fmt(d.last_change_at), d.version_count)])
    filters = sorted(set(request.GET) & {"region", "site", "constructeur", "modele", "equipement", "role",
                                         "statut", "collecte", "supervision", "jamais_sauvegarde", "archives"})
    require_audit(AuditEvent.Action.EXPORT, request=request, object_type="device",
              message=f"Export CSV de l'inventaire ({count} équipements).",
              details={"lignes": count, "filtres": filters, "recherche_textuelle": bool(request.GET.get("q"))})
    return response


# --- Fiche équipement -----------------------------------------------------------

TABS = [
    ("general", "Vue générale", "layout-grid", "devices.view_device"),
    ("configuration", "Configuration actuelle", "file-code", "configurations.view_config_content"),
    ("services", "Services clients", "network", "configurations.view_config_content"),
    ("versions", "Historique des versions", "history", "configurations.view_config_content"),
    ("comparaison", "Comparaison", "git-compare", "configurations.compare_versions"),
    ("sauvegardes", "Sauvegardes", "hard-drive-download", "integrations.view_collectionresult"),
    ("changements", "Changements", "git-commit-horizontal", "configurations.view_configversion"),
    ("connexions", "Connexions réseau", "plug", "audit.view_deviceaccessevent"),
    ("intervenants", "Intervenants", "users", "audit.view_operator"),
    ("anomalies", "Anomalies", "triangle-alert", "integrations.view_syncanomaly"),
]
# Icônes des onglets (sprite) : icon="layout-grid" icon="file-code" icon="history" icon="git-compare"
# icon="hard-drive-download" icon="git-commit-horizontal" icon="plug" icon="users" icon="triangle-alert"
TAB_PERMS = {key: perm for key, _l, _i, perm in TABS}


def get_device(request, pk):
    device = get_object_or_404(
        Device.objects.select_related("site", "site__region", "device_type", "device_type__manufacturer"), pk=pk)
    if not device_in_scope(request.user, device):
        log_event(AuditEvent.Action.ACCESS_DENIED, request=request, outcome=AuditEvent.Outcome.FAILURE,
                  object_type="device", object_id=pk)
        raise Http404
    return device


def device_versions(device):
    return (ConfigVersion.objects.filter(device=device, commit__is_reachable=True)
            .select_related("commit", "config_file", "attribution", "attribution__operator", "observation", "review")
            .order_by("-committed_at", "-id"))


def _activity_specs(device):
    now = timezone.now()
    start = (timezone.localtime(now) - timedelta(days=365)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    tz = timezone.get_current_timezone()
    rows = dict(device_versions(device).filter(committed_at__gte=start)
                .annotate(m=TruncMonth("committed_at", tzinfo=tz)).values_list("m")
                .annotate(n=Count("id")).values_list("m", "n"))
    months, values = [], []
    cursor = start
    names = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
    while cursor <= timezone.localtime(now):
        key = next((m for m in rows if m.year == cursor.year and m.month == cursor.month), None)
        months.append(f"{names[cursor.month - 1]} {cursor:%y}")
        values.append(rows.get(key, 0) if key else 0)
        cursor = (cursor + timedelta(days=32)).replace(day=1)
    lines = (device_versions(device).filter(committed_at__gte=now - timedelta(days=90))
             .order_by("committed_at"))
    labels = [timezone.localtime(v.committed_at).strftime("%d/%m") for v in lines]
    return {
        "device_months": bar(months, values, "Changements", unit="changements", category="Mois"),
        "device_lines": stacked(labels, [("Lignes ajoutées", [v.lines_added for v in lines], "primary"),
                                         ("Lignes supprimées", [v.lines_removed for v in lines], "accent")],
                                unit="lignes", category="Changement"),
    }


@require_perm("devices.view_device")
def device_detail(request, pk, tab="general"):
    if tab not in TAB_PERMS:
        raise Http404
    if not request.user.has_perm(TAB_PERMS[tab]):
        log_event(AuditEvent.Action.ACCESS_DENIED, request=request, outcome=AuditEvent.Outcome.FAILURE,
                  message=f"Onglet refusé : {tab}", object_type="device", object_id=pk)
        raise PermissionDenied
    device = get_device(request, pk)
    tabs = [{"key": k, "label": label, "icon": icon_name} for k, label, icon_name, perm in TABS
            if request.user.has_perm(perm)]
    context = {"device": device, "tabs": tabs, "tab": tab,
               "logging_sources": LogSource.objects.filter(is_enabled=True).exists()}

    if tab in ("configuration", "services", "versions", "comparaison"):
        from configurations import views as config_views

        return config_views.device_tab(request, device, tab, context)

    if tab == "general":
        versions = device_versions(device)
        latest = versions.first()
        now = timezone.now()
        context.update(timeline_context(request, device, versions))
        context["recent_count"] = versions.filter(committed_at__gte=now-timedelta(days=30), committed_at__lt=now).count()
        if request.user.has_perm("audit.view_operator") and context["logging_sources"]:
            context["confirmed_count"] = versions.filter(attribution__level="confirmed").aggregate(
                n=Count("attribution__operator", distinct=True))["n"]
        nodes = OxidizedNode.objects.filter(match__device=device).select_related("match")
        context.update({
            "latest_version": latest,
            "nodes": nodes,
            "open_anomalies": SyncAnomaly.objects.filter(device=device, is_open=True).count(),
            "specs": visible_specs(_activity_specs(device)),
        })
    elif tab == "sauvegardes":
        results = CollectionResult.objects.filter(node__match__device=device).select_related("node")
        context["page_obj"] = paginate(request, results.order_by("-attempt_at"))
        context["page_sizes"] = PAGE_SIZES
        context["nodes"] = OxidizedNode.objects.filter(match__device=device)
    elif tab == "changements":
        qs = change_queryset(request.user).filter(device=device).order_by("-committed_at", "-id")
        context["page_obj"] = paginate(request, qs)
        context["page_sizes"] = PAGE_SIZES
        context["can_compare"] = request.user.has_perm("configurations.compare_versions")
        context["commit_count"] = qs.values("commit").distinct().count()
    elif tab == "connexions":
        events = (DeviceAccessEvent.objects.filter(device=device)
                  .select_related("source", "account__operator").order_by("-occurred_at"))
        context["page_obj"] = paginate(request, events)
        context["page_sizes"] = PAGE_SIZES
    elif tab == "intervenants":
        context["operators"] = (ChangeAttribution.objects.filter(version__device=device, operator__isnull=False)
                                .values("operator", "operator__display_name", "level")
                                .annotate(n=Count("id"), last=Max("version__committed_at"))
                                .order_by("operator__display_name", "level"))
        context["accounts"] = (DeviceAccessEvent.objects.filter(device=device)
                               .values("account_name", "account__operator__display_name")
                               .annotate(logins=Count("id", filter=Q(kind="login_success")),
                                         failures=Count("id", filter=Q(kind="login_failure")),
                                         commands=Count("id", filter=Q(kind="config_command")),
                                         last=Max("occurred_at"))
                               .order_by("-last"))
    elif tab == "anomalies":
        context["anomalies"] = SyncAnomaly.objects.filter(device=device).order_by("-is_open", "-last_seen_at")
    return render(request, f"devices/tab_{tab}.html", context)


# --- Sauvegardes, anomalies -------------------------------------------------------

BACKUP_SORTS = {"nom": "name", "ip": "ip", "modele": "model", "statut": "collection_status",
                "tentative": "last_attempt_at", "reussite": "last_success_at", "duree": "last_duration"}


@require_perm("integrations.view_oxidizednode")
def backups(request):
    nodes = OxidizedNode.objects.filter(is_present=True).select_related(
        "match", "match__device", "match__device__site", "match__device__site__region")
    devices = scope_queryset(Device.objects.all(), request.user)

    filters = DeviceFilters(request.GET)
    if filters.active or any(user_scope(request.user)):
        devices = filters.apply(devices)
        nodes = nodes.filter(match__device__in=devices, match__is_active=True)
    counts = dict(nodes.values_list("collection_status").annotate(n=Count("id")).values_list("collection_status", "n"))
    status = request.GET.get("statut")
    if status == "waiting":
        nodes = nodes.filter(collection_status__in=["pending", "unknown"])
    elif status in OxidizedNode.CollectionStatus.values:
        nodes = nodes.filter(collection_status=status)
    text = (request.GET.get("q") or "").strip()[:100]
    if text:
        nodes = nodes.filter(Q(name__icontains=text) | Q(ip__startswith=text))
    nodes, sort = apply_sort(request, nodes, BACKUP_SORTS, "nom")
    stale_limit = timezone.now() - timedelta(days=3)
    return render(request, "devices/backups.html", {
        "page_obj": paginate(request, nodes), "page_sizes": PAGE_SIZES, "counts": counts,
        "statuses": OxidizedNode.CollectionStatus.choices, "stale_limit": stale_limit,
        "waiting": counts.get("pending", 0) + counts.get("unknown", 0),
        "never_saved": devices.filter(in_oxidized=True, last_success_at__isnull=True).count(),
        "unmonitored": devices.filter(in_oxidized=False, netbox_id__isnull=False)
        .exclude(status=Device.Status.ARCHIVED).count(),
    })


@require_perm("integrations.view_syncanomaly")
def anomalies(request):
    qs = SyncAnomaly.objects.select_related("device", "node")
    devices = scope_queryset(Device.objects.all(), request.user)
    filters = DeviceFilters(request.GET)
    if filters.active or any(user_scope(request.user)):
        qs = qs.filter(device__in=filters.apply(devices))
    opened = qs.filter(is_open=True)
    state = request.GET.get("etat", "ouvertes")
    if state == "ouvertes":
        qs = qs.filter(is_open=True)
    elif state == "resolues":
        qs = qs.filter(is_open=False)
    if request.GET.get("type") in SyncAnomaly.Kind.values:
        qs = qs.filter(kind=request.GET["type"])
    if request.GET.get("gravite") in SyncAnomaly.Severity.values:
        qs = qs.filter(severity=request.GET["gravite"])
    kinds = (opened.values_list("kind").annotate(n=Count("id")).order_by("-n"))
    labels = dict(SyncAnomaly.Kind.choices)
    return render(request, "devices/anomalies.html", {
        "page_obj": paginate(request, qs.order_by("-is_open", "-last_seen_at")), "page_sizes": PAGE_SIZES,
        "state": state, "kinds": SyncAnomaly.Kind.choices, "severities": SyncAnomaly.Severity.choices,
        "kind_counts": [(k, labels.get(k, k), n) for k, n in kinds],
    })


# --- Analyse par zone ---------------------------------------------------------------

def _zone_rows(user, group_field, label_field, period_start, extra_filter=None, filters=None):
    devices = scope_queryset(Device.objects.exclude(status=Device.Status.ARCHIVED), user)
    if filters:
        devices = filters.apply(devices)
    if extra_filter:
        devices = devices.filter(**extra_filter)
    rows = {r[group_field]: r for r in devices.values(group_field, label_field).annotate(
        total=Count("id"),
        supervised=Count("id", filter=Q(in_oxidized=True)),
        failures=Count("id", filter=Q(collection_status="failure")),
        never=Count("id", filter=Q(in_oxidized=True, last_success_at__isnull=True)),
    )}
    versions = ConfigVersion.objects.filter(commit__is_reachable=True, device__in=devices,
                                             committed_at__gte=period_start)
    changes = dict(versions.values_list(f"device__{group_field}").annotate(n=Count("id"))
                   .values_list(f"device__{group_field}", "n"))
    anomalies = dict(SyncAnomaly.objects.filter(is_open=True, device__in=devices)
                     .values_list(f"device__{group_field}").annotate(n=Count("id"))
                     .values_list(f"device__{group_field}", "n"))
    operators = dict(versions.filter(attribution__operator__isnull=False)
                     .values_list(f"device__{group_field}").annotate(n=Count("attribution__operator", distinct=True))
                     .values_list(f"device__{group_field}", "n"))
    result = []
    for key, row in rows.items():
        result.append({"id": key, "name": row[label_field] or "Non renseigné", "total": row["total"],
                       "supervised": row["supervised"], "failures": row["failures"], "never": row["never"],
                       "changes": changes.get(key, 0), "anomalies": anomalies.get(key, 0),
                       "operators": operators.get(key, 0),
                       "coverage": round(100 * row["supervised"] / row["total"], 1) if row["total"] else None})
    return sorted(result, key=lambda r: (-r["failures"], -r["changes"], r["name"]))


def _zone_specs(rows, url_name):
    from django.urls import reverse

    top = sorted(rows, key=lambda r: -r["changes"])[:12]
    fail = sorted(rows, key=lambda r: -r["failures"])[:12]
    link = (lambda r: reverse(url_name, args=[r["id"]]) if r["id"] else None)
    return {
        "zone_changes": bar([r["name"] for r in top], [r["changes"] for r in top], "Changements (30 jours)",
                            horizontal=True, links=[link(r) for r in top], unit="changements", category="Zone"),
        "zone_failures": bar([r["name"] for r in fail], [r["failures"] for r in fail], "Échecs de collecte",
                             tone="danger", horizontal=True, links=[link(r) for r in fail], unit="équipements",
                             category="Zone"),
    }


@require_perm("devices.view_device")
def zones(request):
    since = timezone.now() - timedelta(days=30)
    rows = _zone_rows(request.user, "site__region", "site__region__name", since, filters=DeviceFilters(request.GET))
    return render(request, "devices/zones.html", {
        "rows": rows, "specs": visible_specs(_zone_specs(rows, "devices:region")), "level": "region",
        "has_pop": False,
    })


@require_perm("devices.view_device")
def region_detail(request, pk):
    regions = Region.objects.all()
    if any(user_scope(request.user)):
        regions = regions.filter(sites__devices__in=scope_queryset(Device.objects.all(), request.user)).distinct()
    region = get_object_or_404(regions, pk=pk)
    since = timezone.now() - timedelta(days=30)
    rows = _zone_rows(request.user, "site", "site__name", since, {"site__region": region}, DeviceFilters(request.GET))
    return render(request, "devices/zone_region.html", {
        "region": region, "rows": rows, "specs": visible_specs(_zone_specs(rows, "devices:site")),
    })


@require_perm("devices.view_device")
def site_detail(request, pk):
    site = get_object_or_404(Site.objects.select_related("region"), pk=pk)
    devices = scope_queryset(Device.objects.filter(site=site), request.user).select_related(
        "device_type", "device_type__manufacturer").order_by("name")
    if any(user_scope(request.user)) and not devices.exists():
        raise Http404
    devices = DeviceFilters(request.GET).apply(devices)
    since = timezone.now() - timedelta(days=30)
    changes = change_queryset(request.user).filter(device__in=devices).order_by("-committed_at")
    return render(request, "devices/zone_site.html", {
        "site": site, "devices": devices, "latest_changes": changes[:15],
        "changes_30d": changes.filter(committed_at__gte=since).count(),
        "open_anomalies": SyncAnomaly.objects.filter(is_open=True, device__in=devices).count(),
    })


def timeline_context(request, device, versions):
    from audit.models import ChangeReviewTransition

    streams = {}
    def add(key, label, rows, origin, field):
        streams[key] = (label, rows, origin, field)

    can = request.user.has_perm
    if can("integrations.view_collectionresult"):
        results = CollectionResult.objects.filter(node__match__device=device)
        add("success", "Sauvegarde réussie", results.filter(outcome="success"), "Oxidized", "attempt_at")
        add("failure", "Échec de collecte", results.filter(outcome="failure"), "Oxidized", "attempt_at")
    if can("configurations.view_configversion"):
        add("change", "Changement détecté", versions, "Git", "committed_at")
    if can("audit.view_changeattribution"):
        confirmed = versions.filter(attribution__level="confirmed", attribution__intervention_at__isnull=False)
        add("confirmed", "Intervention confirmée", confirmed, "Attribution", "attribution__intervention_at")
    if can("audit.view_changereview"):
        transitions = ChangeReviewTransition.objects.filter(review__version__in=versions)
        add("review", "Justification ajoutée", transitions.filter(to_status="pending"), "Portail", "occurred_at")
        add("validation", "Validation", transitions.filter(to_status="validated"), "Portail", "occurred_at")
    if can("integrations.view_syncanomaly"):
        add("anomaly", "Anomalie détectée", SyncAnomaly.objects.filter(device=device), "Synchronisation", "first_seen_at")
    selected = request.GET.get("evenement")
    timeline = []
    for key, (label, rows, origin, field) in streams.items():
        if selected in streams and selected != key:
            continue
        dates = rows.order_by("-" + field).values_list(field, flat=True)[:50]
        timeline.extend((date, label, origin) for date in dates)
    return {"timeline": sorted(timeline, reverse=True)[:50],
            "event_choices": [(key, stream[0]) for key, stream in streams.items()]}
