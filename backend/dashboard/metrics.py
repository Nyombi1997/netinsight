"""Indicateurs du tableau de bord, calculés à partir de PostgreSQL.

Définitions (aucune valeur codée en dur) :
- équipements : équipements non archivés (NetBox + non référencés) ;
- supervisés : équipements associés à une source Oxidized active ;
- collectes réussies / en échec : dernier résultat des sources Oxidized
  présentes (indicateur Oxidized, à distinguer du statut consolidé des
  équipements, qui exclut par exemple les correspondances à vérifier) ;
- taux de réussite : réussites / (réussites + échecs) des sources
  Oxidized concernées ; les équipements non supervisés n'y figurent pas ;
- couverture : équipements NetBox supervisés / équipements NetBox ;
- changements : versions de configuration (une par fichier et par
  commit) rattachées à un équipement, à distinguer des commits Git.
"""

from collections import Counter, OrderedDict
from datetime import timedelta
from urllib.parse import urlencode

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from configurations.models import ConfigVersion
from configurations.queries import annotate_local_time, working_condition
from core.models import PortalSetting
from core.listing import parse_period
from core.permissions import scope_queryset, user_scope
from core.worktime import WorkingHours
from devices.models import Device, Manufacturer, Region, Site
from integrations.models import CollectionResult, OxidizedNode, Source, SourceState, SyncAnomaly, SyncRun

WEEKDAY_LABELS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
FILTER_KEYS = ("region", "site", "constructeur", "equipement")


def _int(value):
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


class DeviceFilters:
    def __init__(self, params):
        self.region = _int(params.get("region"))
        self.site = _int(params.get("site"))
        self.manufacturer = _int(params.get("constructeur"))
        self.device = _int(params.get("equipement"))

    @property
    def active(self):
        return any((self.region, self.site, self.manufacturer, self.device))

    def apply(self, queryset, prefix=""):
        p = f"{prefix}__" if prefix else ""
        if self.region:
            queryset = queryset.filter(**{f"{p}site__region_id": self.region})
        if self.site:
            queryset = queryset.filter(**{f"{p}site_id": self.site})
        if self.manufacturer:
            queryset = queryset.filter(**{f"{p}device_type__manufacturer_id": self.manufacturer})
        if self.device:
            queryset = queryset.filter(**{f"{p}pk": self.device} if not prefix else {f"{prefix}_id": self.device})
        return queryset

    def params(self):
        values = {"region": self.region, "site": self.site, "constructeur": self.manufacturer,
                  "equipement": self.device}
        return {k: v for k, v in values.items() if v}


def _link(name, **params):
    params = {k: v for k, v in params.items() if v not in (None, "")}
    url = reverse(name)
    return f"{url}?{urlencode(params)}" if params else url


def _ratio(part, total):
    return round(100.0 * part / total, 1) if total else None


def source_states():
    from integrations.management.commands.sync_scheduler import intervals
    """État des sources NetBox, Oxidized et Git, d'après la dernière synchronisation."""
    states = {s.source: s for s in SourceState.objects.all()}
    result = []
    for source, label in ((Source.NETBOX, "NetBox"), (Source.OXIDIZED, "Oxidized"), (Source.GIT, "Git")):
        state = states.get(source)
        if state is None or state.last_attempt_at is None:
            status, text = "unknown", "Jamais synchronisée"
        elif state.last_status == "success":
            status, text = "ok", "Opérationnelle"
            if state.last_success_at and timezone.now() - state.last_success_at > timedelta(seconds=2 * intervals()[source]):
                status, text = "stale", "Données anciennes"
        else:
            status, text = "error", "En erreur"
        result.append({
            "source": source, "label": label, "status": status, "text": text,
            "last_success_at": state.last_success_at if state else None,
            "last_attempt_at": state.last_attempt_at if state else None,
            "error": state.last_error if state and status == "error" else "",
            "failures": state.consecutive_failures if state else 0,
        })
    return result


def _days(period, versions):
    tz = timezone.get_current_timezone()
    if period.key in ("aujourdhui", "24h"):
        from django.db.models.functions import TruncHour

        rows = dict(versions.annotate(bucket=TruncHour("committed_at", tzinfo=tz))
                    .values("bucket").annotate(n=Count("id")).values_list("bucket", "n"))
        hour = timezone.localtime(period.start).replace(minute=0, second=0, microsecond=0)
        keys = []
        while hour < period.end:
            keys.append(hour)
            hour += timedelta(hours=1)
        return [k.strftime("%d/%m %Hh") for k in keys], [rows.get(k, 0) for k in keys]
    rows = dict(versions.annotate(d=TruncDate("committed_at", tzinfo=tz)).values_list("d")
                .annotate(n=Count("id")).values_list("d", "n"))
    if period.start:
        first = timezone.localtime(period.start).date()
        last = timezone.localtime(period.end - timedelta(microseconds=1)).date()
    elif rows:
        first, last = min(rows), max(rows)
    else:
        return [], []
    if period.key == "12m" or (last - first).days > 370:
        # Conserver tous les changements quand une série journalière est trop dense.
        months = Counter()
        for day, count in rows.items():
            months[day.year, day.month] += count
        start = first.year * 12 + first.month - 1
        stop = last.year * 12 + last.month
        keys = [(n // 12, n % 12 + 1) for n in range(start, stop)]
        return [f"{month:02d}/{year}" for year, month in keys], [months[key] for key in keys]
    if period.key == "90j":
        keys = [first + timedelta(days=i) for i in range(0, (last - first).days + 1, 7)]
        return [k.strftime("%d/%m") for k in keys], [
            sum(rows.get(k + timedelta(days=j), 0) for j in range(7)) for k in keys]
    labels, values = [], []
    day = first
    while day <= last:
        labels.append(day.strftime("%d/%m"))
        values.append(rows.get(day, 0))
        day += timedelta(days=1)
    return labels, values


def build_dashboard(user, params, now=None):
    now = now or timezone.now()
    period = parse_period(params, default="30j", now=now)
    filters = DeviceFilters(params)
    link_params = filters.params()

    all_devices = filters.apply(scope_queryset(Device.objects.all(), user))
    devices = all_devices.exclude(status=Device.Status.ARCHIVED)
    restricted = filters.active or any(user_scope(user))

    status_counts = dict(devices.values_list("status").annotate(n=Count("id")).values_list("status", "n"))
    total = sum(status_counts.values())
    netbox = Q(netbox_id__isnull=False, in_netbox=True)
    monitored = Q(in_oxidized=True)
    totals = devices.aggregate(netbox=Count("id", filter=netbox), monitored=Count("id", filter=monitored),
                               both=Count("id", filter=netbox & monitored),
                               never=Count("id", filter=monitored & Q(last_success_at__isnull=True)))
    netbox_total, supervised = totals["netbox"], totals["monitored"]
    supervised_netbox, never_saved = totals["both"], totals["never"]
    site_count = (Site.objects.filter(devices__in=devices).distinct().count() if restricted
                  else Site.objects.count())

    nodes = OxidizedNode.objects.filter(is_present=True)
    if restricted:
        nodes = nodes.filter(match__device__in=all_devices, match__is_active=True)
    node_counts = dict(nodes.values_list("collection_status").annotate(n=Count("id"))
                       .values_list("collection_status", "n"))
    ox_success = node_counts.get(OxidizedNode.CollectionStatus.SUCCESS, 0)
    ox_failure = node_counts.get(OxidizedNode.CollectionStatus.FAILURE, 0)

    anomalies = SyncAnomaly.objects.filter(is_open=True)
    if restricted:
        anomalies = anomalies.filter(device__in=all_devices)

    versions = ConfigVersion.objects.filter(commit__is_reachable=True, device__in=all_devices)
    in_period = period.filter(versions, "committed_at")
    rolling = versions.filter(committed_at__lt=now, committed_at__gte=now - timedelta(days=7)).aggregate(
        week=Count("id"), day=Count("id", filter=Q(committed_at__gte=now - timedelta(hours=24))))
    changes_24h, changes_7d = rolling["day"], rolling["week"]
    period_counts = in_period.aggregate(changes=Count("id"), commits=Count("commit", distinct=True),
                                        devices=Count("device", distinct=True))

    # Répartition horaire et hebdomadaire (fuseau du portail).
    tz = timezone.get_current_timezone()
    setting = PortalSetting.load()
    work = WorkingHours(setting)
    detected = annotate_local_time(in_period, "committed_at", "det")
    hourly = detected.values("det_h", "det_wd").annotate(
        total=Count("id"), working=Count("id", filter=working_condition("det", setting)))
    hours, working, weekdays = Counter(), Counter(), Counter()
    for row in hourly:
        hours[row["det_h"]] += row["total"]
        working[row["det_h"]] += row["working"]
        weekdays[row["det_wd"]] += row["total"]
    detected_off = sum(hours.values()) - sum(working.values())
    known = annotate_local_time(in_period.filter(attribution__level="confirmed", attribution__intervention_at__isnull=False),
                                "attribution__intervention_at", "itv")
    interventions = known.aggregate(total=Count("id"), off=Count("id", filter=~working_condition("itv", setting)))

    by_hour = dict(known.values("itv_h").annotate(n=Count("id")).values_list("itv_h", "n"))
    day_labels, day_values = _days(period, in_period)

    collections = period.filter(CollectionResult.objects.filter(node__in=nodes), "attempt_at")
    coll_rows = (collections.annotate(d=TruncDate("attempt_at", tzinfo=tz)).values("d", "outcome")
                 .annotate(n=Count("id")).order_by("d"))
    coll_days = OrderedDict()
    for row in coll_rows:
        coll_days.setdefault(row["d"], Counter())[row["outcome"]] += row["n"]

    def top(field, label_field, limit=10):
        rows = (in_period.values(field, label_field).annotate(n=Count("id")).order_by("-n", label_field)[:limit])
        return [{"id": r[field], "label": r[label_field] or "Non renseigné", "value": r["n"]} for r in rows]

    status_labels = dict(Device.Status.choices)
    status_order = ["success", "to_verify", "pending", "unreferenced", "failure", "unmonitored"]

    region_count = (devices.exclude(site__region=None).values("site__region").distinct().count()
                    if restricted else Region.objects.count())
    anomaly_count = anomalies.count()
    kpis_primary = [
        {"key": "total", "label": "Total des équipements", "icon": "server", "value": total,
         "sub": f"dont {netbox_total} référencés dans NetBox", "url": _link("devices:list", **link_params)},
        {"key": "sites", "label": "Sites", "icon": "map-pin", "value": site_count,
         "sub": f"{region_count} régions", "url": _link("devices:zones", **link_params)},
        {"key": "supervised", "label": "Équipements supervisés", "icon": "monitor", "value": supervised,
         "sub": "associés à une source Oxidized", "url": _link("devices:list", supervision="oui", **link_params)},
        {"key": "ox_success", "label": "Dernières collectes réussies", "icon": "circle-check",
         "value": ox_success, "sub": f"sur {sum(node_counts.values())} sources Oxidized", "tone": "success",
         "url": _link("devices:backups", statut="success", **link_params)},
        {"key": "ox_failure", "label": "Dernières collectes en échec", "icon": "x", "value": ox_failure,
         "sub": "dernier résultat Oxidized", "tone": "danger" if ox_failure else "",
         "url": _link("devices:backups", statut="failure", **link_params)},
        {"key": "anomalies", "label": "Anomalies ouvertes", "icon": "triangle-alert", "value": anomaly_count,
         "sub": "rapprochement et synchronisation", "tone": "warning" if anomaly_count else "",
         "url": _link("devices:anomalies", **link_params)},
    ]
    for card, short in zip(kpis_primary, ("Équipements", "Sites", "Supervisés", "Réussites", "Échecs", "Anomalies"), strict=True):
        card["short"] = short
    success_rate = _ratio(ox_success, ox_success + ox_failure)
    coverage = _ratio(supervised_netbox, netbox_total)
    kpis_secondary = [
        {"key": "changes_24h", "label": "Changements sur 24 h", "icon": "git-commit-horizontal",
         "value": changes_24h, "sub": "versions détectées", "url": _link("configurations:changes", periode="24h", **link_params)},
        {"key": "changes_7d", "label": "Changements sur 7 jours", "icon": "calendar-range", "value": changes_7d,
         "sub": "versions détectées", "url": _link("configurations:changes", periode="7j", **link_params)},
        {"key": "modified", "label": "Équipements modifiés", "icon": "file-pen", "value": period_counts["devices"],
         "sub": period.label.lower(), "url": _link("configurations:changes", periode=period.key,
                                                   du=params.get("du"), au=params.get("au"), **link_params)},
        {"key": "never_saved", "label": "Jamais sauvegardés", "icon": "hard-drive", "value": never_saved,
         "sub": "supervisés sans sauvegarde réussie", "tone": "danger" if never_saved else "",
         "url": _link("devices:list", jamais_sauvegarde="1", **link_params)},
        {"key": "success_rate", "label": "Taux de réussite des collectes", "icon": "gauge",
         "value": success_rate, "is_pct": True,
         "sub": f"{ox_success} réussies / {ox_success + ox_failure} collectes Oxidized",
         "url": _link("devices:backups", **link_params)},
        {"key": "coverage", "label": "Couverture de supervision", "icon": "shield-check", "value": coverage,
         "is_pct": True, "sub": f"{supervised_netbox} sur {netbox_total} équipements NetBox",
         "url": _link("devices:list", supervision="non", **link_params)},
    ]

    charts = {
        "changes_per_day": {"labels": day_labels, "values": day_values},
        "collections": {
            "labels": [d.strftime("%d/%m") for d in coll_days],
            "success": [c.get("success", 0) for c in coll_days.values()],
            "failure": [c.get("failure", 0) for c in coll_days.values()],
        },
        "status": {
            "labels": [status_labels[s] for s in status_order if status_counts.get(s)],
            "keys": [s for s in status_order if status_counts.get(s)],
            "values": [status_counts[s] for s in status_order if status_counts.get(s)],
        },
        "top_devices": top("device", "device__name"),
        "by_manufacturer": top("device__device_type__manufacturer", "device__device_type__manufacturer__name"),
        "by_site": top("device__site", "device__site__name"),
        "by_region": top("device__site__region", "device__site__region__name"),
        "hours": {"working": [working[h] for h in range(24)], "labels": [f"{h:02d} h" for h in range(24)], "values": [hours.get(h, 0) for h in range(24)]},
        "weekdays": {"labels": WEEKDAY_LABELS, "values": [weekdays.get(d, 0) for d in range(1, 8)]},
        "off_hours": {
            "detected": detected_off, "detected_total": period_counts["changes"],
            "interventions": interventions["off"], "interventions_known": interventions["total"],
            "working_hours": work.describe(),
        },
    }

    from audit.models import LogSource

    sources = source_states()
    available = {s["source"] for s in sources if s["last_success_at"]}
    git = Source.GIT in available
    ox = Source.OXIDIZED in available
    nb = Source.NETBOX in available
    logs = LogSource.objects.filter(is_enabled=True).exists()
    inventory = nb or ox
    requirements = [inventory, nb, ox, ox, ox, bool(available), git, git, git, ox, ox, nb and ox]
    explanations = [
        "Portail · équipements non archivés, y compris ceux connus uniquement par Oxidized.",
        "Inventaire NetBox · sites distincts du périmètre.",
        "Portail · équipements actifs associés à Oxidized, une fois par équipement.",
        "Oxidized · nœuds présents dont le dernier résultat est réussi, même sans association.",
        "Oxidized · nœuds présents dont le dernier résultat est en échec.",
        "Portail · anomalies de synchronisation encore ouvertes, plusieurs possibles par équipement.",
        "Git · versions rattachées détectées pendant les 24 dernières heures.",
        "Git · versions rattachées détectées pendant les 168 dernières heures.",
        "Git · équipements distincts avec au moins une version sur la période.",
        "Oxidized · équipements supervisés sans date de réussite connue.",
        "Oxidized · derniers succès divisés par les derniers succès et échecs, états inconnus exclus.",
        "Portail · équipements NetBox associés à Oxidized divisés par le parc NetBox actif.",
    ]
    for card, enabled, tip in zip(kpis_primary + kpis_secondary, requirements, explanations, strict=True):
        card["tip"] = tip + " Filtres et droits appliqués."
        if not enabled or card["value"] is None:
            card.update(value=None, sub="Indisponible")
    if not nb:
        kpis_primary[0]["sub"] = "NetBox indisponible"

    trace = []
    operators = []
    if git:
        counts = in_period.aggregate(
            pending=Count("id", filter=Q(review__isnull=True) | Q(review__status="to_justify")),
            unknown=Count("id", filter=Q(attribution__isnull=True) | Q(attribution__level="unidentified")),
            active=Count("attribution__operator", distinct=True, filter=Q(attribution__level="confirmed")))
        def indicator(label, value, **options):
            trace.append((label, value, _link("configurations:changes", periode=period.key,
                          du=params.get("du"), au=params.get("au"), **link_params, **options)))
        indicator("Sans justification", counts["pending"], justification="to_justify")
        indicator("Détections hors horaires", detected_off, hors_horaires="detection")
        if logs:
            indicator("Sans attribution", counts["unknown"], attribution="none")
            indicator("Intervenants confirmés distincts", counts["active"], actifs="1")
        if interventions["total"]:
            indicator("Interventions confirmées hors horaires", interventions["off"], hors_horaires="intervention")
        if logs and user.has_perm("audit.view_operator"):
            operators = list(in_period.filter(attribution__level="confirmed", attribution__operator__isnull=False)
                             .values("attribution__operator", "attribution__operator__display_name")
                             .annotate(n=Count("id")).order_by("-n", "attribution__operator")[:10])

    details = [
        ("Référencés dans NetBox", netbox_total if nb else None),
        ("Nœuds Oxidized présents", sum(node_counts.values()) if ox else None),
        ("Équipements associés", supervised if ox else None),
        ("Non supervisés", total - supervised if nb and ox else None),
        ("Sauvegardes disponibles (équipements avec version Git non supprimée)",
         devices.filter(pk__in=versions.exclude(change_type="deleted").values("device")).count() if git else None),
        ("Correspondances à vérifier", nodes.filter(match__is_active=True,
         match__status__in=["to_verify", "ambiguous", "conflict"]).count() if ox else None),
        ("Historiques orphelins (anomalies ouvertes)", anomalies.filter(kind="orphan_history").count() if git else None),
    ]
    last_run = SyncRun.objects.order_by("-started_at").first()
    return {
        "period": period,
        "filters": filters,
        "kpis_primary": kpis_primary,
        "kpis_secondary": kpis_secondary,
        "charts": charts,
        "period_counts": period_counts,
        "consolidated_success": status_counts.get(Device.Status.SUCCESS, 0),
        "oxidized_success": ox_success,
        "oxidized_failure": ox_failure,
        "last_run": last_run,
        "sources": sources, "trace": trace, "details": details, "operators": operators,
        "intervention_hours": {f"{h:02d} h": by_hour.get(h, 0) for h in range(24)},
        "has_git": git, "has_ox": ox, "has_logs": logs, "has_inventory": inventory,
        "generated_at": now,
    }


def filter_choices(user):
    devices = scope_queryset(Device.objects.exclude(status=Device.Status.ARCHIVED), user)
    return {
        "device_choices": devices.only("pk", "name").order_by("name", "pk"),
        "regions": Region.objects.filter(sites__devices__in=devices).distinct().order_by("name"),
        "sites": Site.objects.filter(devices__in=devices).distinct().select_related("region").order_by("name"),
        "manufacturers": Manufacturer.objects.filter(device_types__devices__in=devices).distinct().order_by("name"),
    }


def latest_tables(user, filters, limit=8):
    all_devices = filters.apply(scope_queryset(Device.objects.all(), user))
    changes = (ConfigVersion.objects.filter(commit__is_reachable=True, device__in=all_devices)
               .select_related("device", "device__site", "commit", "config_file", "attribution__operator",
                               "review")
               .order_by("-committed_at", "-id")[:limit])
    failures = (all_devices.filter(collection_status=Device.CollectionStatus.FAILURE)
                .select_related("site", "device_type").order_by("-last_attempt_at")[:limit])
    anomalies = (SyncAnomaly.objects.filter(is_open=True)
                 .filter(Q(device__in=all_devices) | (Q(device__isnull=True) if not filters.active and not any(user_scope(user)) else Q(pk__in=[])))
                 .select_related("device").order_by("-last_seen_at")[:limit])
    recent = (all_devices.filter(in_oxidized=True, last_attempt_at__isnull=False)
              .select_related("site", "device_type", "device_type__manufacturer")
              .order_by("-last_attempt_at", "pk")[:4])
    return {"recent_devices": recent, "latest_changes": changes, "latest_failures": failures, "latest_anomalies": anomalies}


def recent_activity(user, limit=8):
    """Synchronisations et décisions récentes (sans données personnelles sensibles)."""
    from audit.models import ChangeReviewTransition

    items = []
    for run in SyncRun.objects.order_by("-started_at")[:limit]:
        items.append({"at": run.started_at, "icon": "refresh-cw", "kind": "sync", "status": run.status,
                      "text": f"Synchronisation {run.get_trigger_display().lower()} : {run.get_status_display().lower()}",
                      "detail": f"{run.created} créés, {run.updated} modifiés, {run.anomalies} anomalies ouvertes"})
    if user.has_perm("audit.view_changereview"):
        transitions = (scope_queryset(ChangeReviewTransition.objects.select_related("review__version__device"),
                                      user, "review__version__device")
                       .order_by("-occurred_at")[:limit])
        for t in transitions:
            device = t.review.version.device
            items.append({"at": t.occurred_at, "icon": "clipboard-check", "kind": "review", "status": t.to_status,
                          "text": f"Justification : {t.get_to_status_display().lower()}",
                          "detail": f"{device or 'Équipement inconnu'} par {t.username or 'système'}"})
    items.sort(key=lambda item: item["at"], reverse=True)
    return items[:limit]
