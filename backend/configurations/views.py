"""Configurations masquées, historique, comparateur, journal et recherche.

Le contenu n'est jamais lu depuis un chemin fourni par le navigateur :
seules les versions enregistrées (ConfigVersion) sont demandées au
lecteur, qui renvoie un contenu déjà masqué. Les pages affichant un
contenu de configuration ne sont pas mises en cache (no-store).
"""

import hashlib
import hmac

from django.conf import settings
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from audit.models import HEADER_SOURCES, AuditEvent, ChangeReview, LogSource, MaintenanceWindow
from audit.reviews import allowed_actions, window_status
from audit.services import log_event, require_audit
from core.listing import PAGE_SIZES, PERIODS, apply_sort, paginate, parse_period
from core.permissions import device_in_scope, require_perm, scope_queryset
from core.worktime import WorkingHours
from devices.models import Device, DeviceType, Manufacturer, Region, Site
from integrations.models import Source, SourceState

from . import readercore, service_inventory
from .diff import compute_diff, unified_rows
from .gitreader import HASH_RE
from .masking import MaskingBlocked
from .models import ConfigFile, ConfigVersion
from .queries import ATTRIBUTION_FILTERS, REVIEW_FILTERS, change_queryset, filter_changes
from .reader import ReaderUnavailable, get_reader, read_version, reader_mode
from .insights import compare_configurations, header_index, without_header
from .services import CHECKS, compare_services

NO_STORE = "no-store, max-age=0"


def _no_store(response):
    response["Cache-Control"] = NO_STORE
    response["Pragma"] = "no-cache"
    return response


def _read(version):
    """(document, erreur) : jamais d'exception vers le gabarit."""
    try:
        return read_version(version), ""
    except MaskingBlocked as exc:
        return None, str(exc)
    except ReaderUnavailable as exc:
        return None, str(exc)


def _device_versions(device):
    return (ConfigVersion.objects.filter(device=device, commit__is_reachable=True)
            .select_related("commit", "config_file", "attribution", "attribution__operator", "observation", "review")
            .order_by("-committed_at", "-id"))


def device_tab(request, device, tab, context):
    versions = _device_versions(device)
    context["reader_mode"] = reader_mode()
    if tab == "configuration":
        latest = versions.first()
        context["version"] = latest
        if latest is not None:
            context["document"], context["error"] = _read(latest)
            require_audit(AuditEvent.Action.VIEW_CONFIG, request=request, obj=device,
                      outcome=AuditEvent.Outcome.SUCCESS if context["document"] is not None else AuditEvent.Outcome.FAILURE,
                      details={"version": latest.pk, "commit": latest.commit.hash[:12],
                               "restituee": context["document"] is not None})
        return _no_store(render(request, "configurations/tab_configuration.html", context))
    if tab == "services":
        return _device_services(request, device, versions.first(), context)
    if tab == "versions":
        context["page_obj"] = paginate(request, versions, default=50)
        context["page_sizes"] = PAGE_SIZES
        context["can_compare"] = request.user.has_perm("configurations.compare_versions")
        context["commit_count"] = versions.values("commit").distinct().count()
        return render(request, "configurations/tab_versions.html", context)
    return _compare(request, device, versions, context)


def _service_context(request, rows):
    """Filtres, tri et pagination communs à la fiche équipement et à la liste globale."""
    selected = service_inventory.sort_rows(
        service_inventory.filter_rows(rows, request.GET), request.GET.get("tri"))
    return {"page_obj": paginate(request, selected, default=50), "page_sizes": PAGE_SIZES,
            "checks": CHECKS, "total": len(rows),
            "active_count": sum(r.service.active for r in rows),
            "check_count": sum(bool(r.checks) for r in rows),
            "types": sorted({r.service.kind for r in rows if r.service.kind}, key=str.lower)}


def _device_services(request, device, version, context):
    context["version"] = version
    if version is not None:
        document, context["error"] = _read(version)
        rows = []
        if document is not None:
            rows = service_inventory.build_rows(
                [(device, version, service_inventory.version_services(version, document))])
        context.update(_service_context(request, rows))
        context["analysed"] = document is not None
        require_audit(AuditEvent.Action.VIEW_CONFIG, request=request, obj=device,
                      outcome=AuditEvent.Outcome.SUCCESS if document is not None else AuditEvent.Outcome.FAILURE,
                      details={"vue": "services", "version": version.pk, "services": len(rows),
                               "restituee": document is not None})
    return _no_store(render(request, "configurations/tab_services.html", context))


@never_cache
@require_perm("devices.view_device", "configurations.view_config_content")
def services(request):
    """Services clients de tous les équipements du périmètre du compte.

    La recherche textuelle passe par POST : un nom de client ne doit pas
    apparaître dans une URL ni dans les journaux du serveur.
    """
    devices = scope_queryset(Device.objects.exclude(status=Device.Status.ARCHIVED), request.user)
    term = (request.POST.get("q") or "").strip()[:readercore.MAX_TERM_LENGTH]
    context = {"reader_mode": reader_mode(), "term": term}
    inventory = service_inventory.Inventory()
    if context["reader_mode"] != "disabled":
        inventory = service_inventory.load_inventory(devices)
    context.update(_service_context(request, inventory.rows))
    if term:
        found = service_inventory.sort_rows(service_inventory.search_rows(inventory.rows, term), None)
        context.update({"found_count": len(found), "found": found[:service_inventory.MAX_TEXT_RESULTS],
                        "max_results": service_inventory.MAX_TEXT_RESULTS})
    context.update({"inventory": inventory, "device_choices": sorted(
        {r.device.pk: r.device for r in inventory.rows}.values(), key=lambda d: d.name.lower())})
    require_audit(AuditEvent.Action.VIEW_CONFIG, request=request, object_type="services",
                  outcome=AuditEvent.Outcome.SUCCESS if inventory.devices else AuditEvent.Outcome.FAILURE,
                  details={"vue": "services", "equipements": inventory.devices, "services": len(inventory.rows),
                           "non_lus": inventory.failed + inventory.pending, "recherche_textuelle": bool(term)})
    return _no_store(render(request, "configurations/services.html", context))


def _denied(request, kind, pk):
    log_event(AuditEvent.Action.ACCESS_DENIED, request=request, outcome=AuditEvent.Outcome.FAILURE,
              object_type=kind, object_id=pk)
    raise Http404


def _version_of(request, device, value):
    try:
        pk = int(value)
    except (TypeError, ValueError):
        if value:
            raise Http404 from None
        return None
    if not 0 < pk < 2**63:
        raise Http404
    version = ConfigVersion.objects.select_related(
        "commit", "config_file", "attribution", "attribution__operator", "observation", "review").filter(pk=pk).first()
    if version is None or version.device_id != device.pk or not version.commit.is_reachable:
        _denied(request, "configversion", pk)
    return version


def _compare(request, device, versions, context):
    new = _version_of(request, device, request.GET.get("a"))
    old = _version_of(request, device, request.GET.get("de")) if request.GET.get("de") else None
    if new is None:
        new = versions.exclude(change_type=ConfigVersion.ChangeType.DELETED).first()
    if new is not None and old is None:
        previous = new.previous_version
        if (previous is None or previous.device_id != device.pk or not previous.commit.is_reachable
                or previous.change_type == ConfigVersion.ChangeType.DELETED):
            # Version précédente de l'historique de l'équipement (renommages inclus).
            previous = (versions.filter(committed_at__lt=new.committed_at)
                        .exclude(change_type=ConfigVersion.ChangeType.DELETED).first())
        if previous is not None and previous.device_id == device.pk and previous.commit.is_reachable:
            old = previous
    if old is not None and new is not None and old.committed_at > new.committed_at:
        old, new = new, old
    choices = versions.select_related(None).select_related("commit").only(
        "id", "committed_at", "commit__hash", "change_type", "lines_added", "lines_removed")
    context.update({"old": old, "new": new, "choices": choices,
                    "first_version": new is not None and old is None})
    if new is not None and old is not None:
        old_doc, old_error = _read(old)
        new_doc, new_error = _read(new)
        context["error"] = old_error or new_error
        if old_doc is not None and new_doc is not None:
            result = compute_diff(old_doc.lines, new_doc.lines)
            context["diff"] = result
            context["service_changes"] = [] if result.identical else compare_services(old_doc.lines, new_doc.lines)
            context["insights"] = [] if result.identical else compare_configurations(old_doc.lines, new_doc.lines)
            if request.user.has_perm("capacities.details") and old and new.previous_version_id == old.pk:
                from capacities.models import Point
                from capacities.stats import impact
                context["capacity"] = impact(Point.objects.filter(scan__version=new, device=device))
            if (getattr(old, "observation", None) and old.observation.at and
                    getattr(new, "observation", None) and new.observation.at and
                    None not in (old_head := header_index(old_doc.lines), new_head := header_index(new_doc.lines))):
                functional = compute_diff(without_header(old_doc.lines), without_header(new_doc.lines))
                context["functional"] = functional
                if old_doc.lines[old_head] != new_doc.lines[new_head]:
                    result.summary = [(f"Métadonnée {'Cisco' if new.observation.source == 'cisco' else 'Junos'}",
                                       new.observation.label, new.observation.label, 1),
                                      *functional.summary]
            context["unified"] = unified_rows(result)
            context["masked_values"] = max(old_doc.masked_values, new_doc.masked_values)
        require_audit(AuditEvent.Action.VIEW_DIFF, request=request, obj=device,
                  outcome=AuditEvent.Outcome.SUCCESS if "diff" in context else AuditEvent.Outcome.FAILURE,
                  details={"de": old.pk, "a": new.pk, "restituee": "diff" in context})
    work = WorkingHours()
    for version in (old, new):
        if version is not None:
            version.off_hours = work.is_off_hours(version.committed_at)
    return _no_store(render(request, "configurations/tab_compare.html", context))


@never_cache
@require_perm("configurations.view_config_content")
def version_view(request, pk):
    version = get_object_or_404(ConfigVersion.objects.select_related(
        "commit", "config_file", "device", "device__site", "device__site__region"), pk=pk)
    if version.device is None or not device_in_scope(request.user, version.device):
        _denied(request, "configversion", pk)
    document, error = _read(version)
    require_audit(AuditEvent.Action.VIEW_CONFIG, request=request, obj=version.device,
              outcome=AuditEvent.Outcome.SUCCESS if document is not None else AuditEvent.Outcome.FAILURE,
              details={"version": version.pk, "commit": version.commit.hash[:12], "restituee": document is not None})
    return _no_store(render(request, "configurations/version.html", {
        "version": version, "device": version.device, "document": document, "error": error,
        "reader_mode": reader_mode()}))


# --- Journal des changements ---------------------------------------------------

@require_perm("configurations.view_configversion", "devices.export_devices", "audit.view_changeattribution")
def export_changes(request, queryset):
    import csv
    from django.http import HttpResponse
    from devices.views import _csv_safe

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="netinsight-changements.csv"'
    response["Cache-Control"] = "no-store"
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Détection (Kinshasa)", "Équipement", "Site", "Type", "Ajouts", "Suppressions",
                     "Commit", "Attribution", "Justification", "Source", "Commit équipement (Kinshasa)"])
    count = 0
    has_logs = LogSource.objects.filter(is_enabled=True).exists()
    for version in queryset.iterator(chunk_size=500):
        attribution = getattr(version, "attribution", None)
        review = getattr(version, "review", None)
        observation = getattr(version, "observation", None)
        writer.writerow(map(_csv_safe, [
            timezone.localtime(version.committed_at).strftime("%d/%m/%Y %H:%M:%S"), version.device,
            version.device.site, version.get_change_type_display(), version.lines_added, version.lines_removed,
            version.short_hash, attribution.get_level_display() if attribution else ("Non identifiée" if has_logs else "Indisponible"),
            review.get_status_display() if review else "À justifier",
            attribution.get_source_kind_display() if attribution else "",
            timezone.localtime(observation.at).strftime("%d/%m/%Y %H:%M:%S") if observation and observation.at else ""]))
        count += 1
    require_audit(AuditEvent.Action.EXPORT, request=request, object_type="change", details={"lignes": count})
    return response


CHANGE_SORTS = {"date": "committed_at", "equipement": "device__name", "site": "device__site__name",
                "ajouts": "lines_added", "suppressions": "lines_removed", "type": "change_type",
                "attribution": "attribution__level", "justification": "review__status"}


@require_perm("configurations.view_configversion")
def changes(request):
    period = parse_period(request.GET, default="30j")
    if request.GET.get("intervenant") and not request.user.has_perm("audit.view_operator"):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    qs = filter_changes(change_queryset(request.user), request.GET, period)
    totals = qs.aggregate(changes=Count("id"), commits=Count("commit", distinct=True),
                          devices=Count("device", distinct=True))
    qs, sort = apply_sort(request, qs, CHANGE_SORTS, "-date")
    if request.GET.get("export") == "csv":
        return export_changes(request, qs)
    from audit.visibility import visible_operators

    devices = scope_queryset(Device.objects.all(), request.user)
    chips = []
    for key, label in {"q":"Recherche", "periode":"Période", "equipement":"Équipement", "heure":"Heure",
                       "region":"Région", "site":"Site", "constructeur":"Constructeur", "modele":"Modèle",
                       "intervenant":"Intervenant", "justification":"Justification", "attribution":"Attribution",
                       "source":"Source", "type":"Type", "hors_horaires":"Hors horaires", "sans_ticket":"Sans ticket",
                       "actifs":"Intervenants confirmés"}.items():
        if request.GET.get(key):
            remaining = request.GET.copy()
            remaining.pop(key)
            remaining.pop("page", None)
            if key == "periode":
                remaining.pop("du", None)
                remaining.pop("au", None)
            chips.append((key, label, period.label if key == "periode" else request.GET[key][:100], remaining.urlencode()))
    return render(request, "configurations/changes.html", {
        "source_filters": [*HEADER_SOURCES.items(), *LogSource.Kind.choices],
        "chips": chips, "models": DeviceType.objects.filter(pk__in=devices.values("device_type")).order_by("model"),
        "page_obj": paginate(request, qs), "page_sizes": PAGE_SIZES, "period": period, "periods": PERIODS,
        "totals": totals, "review_filters": REVIEW_FILTERS, "attribution_filters": ATTRIBUTION_FILTERS,
        "regions": Region.objects.filter(sites__devices__in=devices).distinct().order_by("name"),
        "device_choices": devices.only("pk", "name").order_by("name", "pk"),
        "sites": Site.objects.filter(devices__in=devices).distinct().order_by("name"),
        "manufacturers": Manufacturer.objects.order_by("name"),
        "operators": visible_operators(request.user).order_by("display_name"),
        "change_types": ConfigVersion.ChangeType.choices,
        "hours": range(24),
        "can_compare": request.user.has_perm("configurations.compare_versions"),
        "working_hours": WorkingHours().describe(),
        "logging_sources": LogSource.objects.filter(is_enabled=True).exists(),
    })


@require_perm("configurations.view_configversion")
def change_detail(request, pk):
    version = get_object_or_404(change_queryset(request.user), pk=pk)
    review = getattr(version, "review", None)
    attribution = getattr(version, "attribution", None) if request.user.has_perm("audit.view_changeattribution") else None
    work = WorkingHours()
    commit_files = (change_queryset(request.user).filter(commit=version.commit)
                    .order_by("config_file__path"))
    return render(request, "configurations/change_detail.html", {
        "v": version, "device": version.device, "review": review,
        "attribution": attribution,
        "events": attribution.events.select_related("source").order_by("occurred_at") if attribution and request.user.has_perm("audit.view_deviceaccessevent") else [],
        "transitions": review.transitions.order_by("occurred_at") if review and request.user.has_perm("audit.view_changereview") else [],
        "actions": allowed_actions(request.user, review),
        "window": window_status(version),
        "detected_off_hours": work.is_off_hours(version.committed_at),
        "intervention_off_hours": work.is_off_hours(attribution.intervention_at) if attribution else None,
        "commit_files": commit_files,
        "logging_sources": LogSource.objects.filter(is_enabled=True).exists(),
        "can_compare": request.user.has_perm("configurations.compare_versions"),
        "statuses": ChangeReview.Status.choices,
        "windows_configured": MaintenanceWindow.objects.filter(is_active=True).exists(),
    })


# --- Recherche dans les configurations --------------------------------------------

def _search_head():
    """Dernier commit importé (référence enregistrée par la synchronisation)."""
    state = SourceState.objects.filter(source=Source.GIT).first()
    head = state.cursor if state else ""
    return head if head and HASH_RE.match(head) else ""


@never_cache
@require_perm("configurations.search_config")
def search(request):
    mode = request.POST.get("type") or "texte"
    term = (request.POST.get("q") or "").strip()
    if mode not in readercore.SEARCH_MODES:
        mode = ""
    context = {"modes": readercore.SEARCH_MODES, "mode": mode, "term": bool(term), "reader_mode": reader_mode(),
               "max_results": settings.CONFIG_SEARCH_MAX_RESULTS}
    if not term:
        return render(request, "configurations/search.html", context)
    try:
        query = readercore.build_query(mode, term)
    except readercore.QueryError as exc:
        require_audit(AuditEvent.Action.SEARCH_CONFIG, request=request, outcome=AuditEvent.Outcome.FAILURE)
        context["error"] = str(exc)
        return render(request, "configurations/search.html", context)

    files = (ConfigFile.objects.filter(is_present=True, node__match__device__isnull=False,
                                       node__match__is_active=True)
             .select_related("node__match__device", "node__match__device__site"))
    devices = scope_queryset(Device.objects.all(), request.user)
    files = files.filter(node__match__device__in=devices)
    by_path = {f.path: f for f in files}
    head = _search_head()
    started = timezone.now()
    results, truncated, blocked = [], False, []
    if not head:
        context["error"] = "Aucun historique Git importé : la recherche est indisponible."
    elif by_path:
        try:
            reader = get_reader()
            results, truncated, blocked = reader.search(head, sorted(by_path), query,
                                                        settings.CONFIG_SEARCH_MAX_RESULTS,
                                                        settings.CONFIG_SEARCH_TIMEOUT)
        except ReaderUnavailable as exc:
            context["error"] = str(exc)
    latest = {}
    for version in (ConfigVersion.objects.filter(config_file__path__in={r["path"] for r in results},
                                                  commit__is_reachable=True)
                    .select_related("commit").order_by("config_file_id", "-committed_at", "-pk")
                    .distinct("config_file_id")):
        latest.setdefault(version.config_file_id, version)
    rows = []
    for item in results:
        cf = by_path.get(item["path"])
        if cf is None:
            continue
        rows.append({"device": cf.node.match.device, "line": item["line"], "excerpt": item["excerpt"],
                     "version": latest.get(cf.pk)})
    context.update({"rows": rows, "truncated": truncated, "blocked_count": len(blocked),
                    "searched_files": len(by_path),
                    "duration": (timezone.now() - started).total_seconds()})
    # Le terme recherché n'est jamais journalisé en clair.
    require_audit(AuditEvent.Action.SEARCH_CONFIG, request=request,
              outcome=AuditEvent.Outcome.FAILURE if context.get("error") else AuditEvent.Outcome.SUCCESS,
              details={"type": mode, "longueur": len(term), "resultats": len(rows),
                       "empreinte": hmac.new(settings.SECRET_KEY.encode(), term.encode(),
                                             hashlib.sha256).hexdigest()[:16]})
    return _no_store(render(request, "configurations/search.html", context))
