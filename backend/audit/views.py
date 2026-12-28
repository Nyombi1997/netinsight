"""Audit et conformité : justifications, fenêtres, journal, connexions, intervenants."""

from collections import defaultdict
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Max, Min, Q
from django.db.models.functions import ExtractHour, ExtractIsoWeekDay
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from configurations.queries import REVIEW_FILTERS, change_queryset, filter_changes
from core.listing import PAGE_SIZES, PERIODS, apply_sort, int_param, paginate, parse_period
from core.permissions import require_perm, scope_queryset
from core.worktime import WorkingHours
from dashboard.charts import bar, stacked, visible_specs
from devices.models import Device, Region, Site

from . import reviews
from .forms import DecisionForm, JustificationForm, MaintenanceWindowForm
from .models import (AuditEvent, ChangeAttribution, ChangeReview, ChangeReviewTransition, DeviceAccessEvent,
                     LogSource, MaintenanceWindow, Operator)
from .services import log_event
from .visibility import visible_operators


# --- Changements à justifier ------------------------------------------------------

@require_perm("audit.view_changereview")
def review_list(request):
    period = parse_period(request.GET, default="30j")
    params = request.GET.copy()
    params.setdefault("justification", "to_justify")
    qs = filter_changes(change_queryset(request.user), params, period)
    current = params.pop("justification")[0]
    base = filter_changes(change_queryset(request.user), params, period)
    counts = base.aggregate(**{
        key: Count("pk", filter=(Q(review__isnull=True) | Q(review__status=key))
                   if key == "to_justify" else Q(review__status=key))
        for key, _ in REVIEW_FILTERS
    })
    qs, sort = apply_sort(request, qs, {"date": "committed_at", "equipement": "device__name"}, "-date")
    devices = scope_queryset(Device.objects.all(), request.user)
    return render(request, "audit/reviews.html", {
        "page_obj": paginate(request, qs), "page_sizes": PAGE_SIZES, "period": period, "periods": PERIODS,
        "counts": counts, "review_filters": REVIEW_FILTERS, "current": current,
        "regions": Region.objects.filter(sites__devices__in=devices).distinct().order_by("name"),
        "device_choices": devices.only("pk", "name").order_by("name", "pk"),
        "sites": Site.objects.filter(devices__in=devices).distinct().order_by("name"),
        "windows_configured": MaintenanceWindow.objects.filter(is_active=True).exists(),
        "logging_sources": LogSource.objects.filter(is_enabled=True).exists(),
        "can_justify": request.user.has_perm("audit.justify_change"),
    })


def _version_for(request, pk):
    version = change_queryset(request.user).filter(pk=pk).first()
    if version is None:
        raise Http404
    return version


@require_POST
@require_perm("audit.justify_change")
def justify(request, pk):
    version = _version_for(request, pk)
    form = JustificationForm(request.POST)
    if form.is_valid():
        try:
            reviews.justify(version, request.user, form.cleaned_data["ticket_reference"],
                            form.cleaned_data["description"], form.cleaned_data["planned_at"], request)
            messages.success(request, "Justification enregistrée : le changement est en attente de validation.")
        except reviews.ReviewError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, " ".join(e for errors in form.errors.values() for e in errors))
    return redirect("configurations:change", pk=version.pk)


@require_POST
@require_perm("audit.validate_change")
def decide(request, pk):
    version = _version_for(request, pk)
    form = DecisionForm(request.POST)
    if form.is_valid():
        try:
            reviews.decide(version, request.user, form.cleaned_data["status"], form.cleaned_data["comment"], request)
            messages.success(request, "Décision enregistrée.")
        except reviews.ReviewError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Décision invalide.")
    return redirect("configurations:change", pk=version.pk)


# --- Fenêtres de maintenance ---------------------------------------------------------

@require_perm("audit.view_maintenancewindow")
def window_list(request):
    return render(request, "audit/windows.html", {
        "windows": MaintenanceWindow.objects.select_related("region", "site").order_by("-is_active", "name"),
        "can_edit": request.user.has_perm("audit.change_maintenancewindow"),
    })


@require_perm("audit.add_maintenancewindow", "audit.change_maintenancewindow")
def window_edit(request, pk=None):
    instance = get_object_or_404(MaintenanceWindow, pk=pk) if pk else MaintenanceWindow()
    form = MaintenanceWindowForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        window = form.save()
        log_event(AuditEvent.Action.MAINTENANCE_WINDOW, request=request, obj=window,
                  message="Fenêtre de maintenance " + ("modifiée" if pk else "créée"),
                  details={"portee": window.scope_label, "jours": window.weekdays,
                           "debut": window.start_time.strftime("%H:%M"), "fin": window.end_time.strftime("%H:%M"),
                           "active": window.is_active})
        messages.success(request, f"Fenêtre « {window.name} » enregistrée.")
        return redirect("audit:windows")
    return render(request, "audit/window_form.html", {"form": form, "window": instance if pk else None})


@require_POST
@require_perm("audit.delete_maintenancewindow")
def window_delete(request, pk):
    window = get_object_or_404(MaintenanceWindow, pk=pk)
    log_event(AuditEvent.Action.MAINTENANCE_WINDOW, request=request, obj=window,
              message="Fenêtre de maintenance supprimée", details={"portee": window.scope_label})
    window.delete()
    messages.success(request, "Fenêtre supprimée.")
    return redirect("audit:windows")


# --- Journal d'audit et connexions au portail -------------------------------------------

def _events(request, actions=None):
    period = parse_period(request.GET, default="7j")
    qs = period.filter(AuditEvent.objects.all(), "occurred_at")
    if actions:
        qs = qs.filter(action__in=actions)
    action = request.GET.get("action")
    if action in AuditEvent.Action.values:
        qs = qs.filter(action=action)
    if request.GET.get("resultat") in AuditEvent.Outcome.values:
        qs = qs.filter(outcome=request.GET["resultat"])
    user = (request.GET.get("utilisateur") or "").strip()[:150]
    if user:
        qs = qs.filter(username__icontains=user)
    ip = (request.GET.get("ip") or "").strip()[:45]
    if ip:
        qs = qs.filter(ip_address__startswith=ip) if ":" in ip or "." in ip else qs.none()
    return period, qs.order_by("-occurred_at", "-id")


ACCESS_BADGES = ("login_success", "login_failure", "logout", "lockout")


@require_perm("audit.view_auditevent")
def journal(request):
    period, qs = _events(request)
    return render(request, "audit/journal.html", {
        "page_obj": paginate(request, qs, default=50), "page_sizes": PAGE_SIZES, "period": period,
        "periods": PERIODS, "actions": AuditEvent.Action.choices, "outcomes": AuditEvent.Outcome.choices,
        "access_badges": ACCESS_BADGES,
    })


@require_perm("audit.view_auditevent")
def connections(request):
    period, qs = _events(request, AuditEvent.CONNECTION_ACTIONS)
    summary = dict(qs.values_list("action").annotate(n=Count("id")).values_list("action", "n"))
    by_user = (qs.values("username", "role").annotate(
        ok=Count("id", filter=Q(action="login_success")),
        ko=Count("id", filter=Q(action="login_failure")),
        locks=Count("id", filter=Q(action="lockout")),
        last=Max("occurred_at")).order_by("-last")[:15])
    return render(request, "audit/connections.html", {
        "page_obj": paginate(request, qs, default=50), "page_sizes": PAGE_SIZES, "period": period,
        "periods": PERIODS, "summary": summary, "by_user": by_user,
        "actions": [(a, l) for a, l in AuditEvent.Action.choices if a in AuditEvent.CONNECTION_ACTIONS],
        "outcomes": AuditEvent.Outcome.choices, "access_badges": ACCESS_BADGES,
    })


# --- Intervenants ------------------------------------------------------------------

def _operator_events(request, period):
    events = period.filter(DeviceAccessEvent.objects.filter(device__isnull=False), "occurred_at")
    events = scope_queryset(events, request.user, prefix="device")
    device = int_param(request.GET, "equipement")
    if device:
        events = events.filter(device_id=device)
    for param, field in (("site", "device__site_id"), ("region", "device__site__region_id")):
        value = int_param(request.GET, param)
        if value:
            events = events.filter(**{field: value})
    return events


@require_perm("audit.view_deviceaccessevent", "audit.view_operator")
def network_connections(request):
    period = parse_period(request.GET, default="30j")
    events = _operator_events(request, period)
    agents = Operator.objects.filter(accounts__events__in=events).distinct().order_by("display_name")
    agent = int_param(request.GET, "agent")
    if agent:
        events = events.filter(account__operator_id=agent)
    source = request.GET.get("source")
    if source in LogSource.Kind.values:
        events = events.filter(source__kind=source)
    counts = events.aggregate(**{k: Count("pk", filter=Q(kind=k)) for k in DeviceAccessEvent.Kind.values})
    kind = request.GET.get("evenement")
    if kind in DeviceAccessEvent.Kind.values:
        events = events.filter(kind=kind)
    events, sort = apply_sort(request, events.select_related("device__site", "account__operator", "source"),
                              {"date": "occurred_at", "equipement": "device__name", "site": "device__site__name",
                               "compte": "account_name", "type": "kind", "source": "source__name"}, "-date")
    devices = scope_queryset(Device.objects.all(), request.user)
    return render(request, "audit/network.html", {
        "period": period, "periods": PERIODS, "page_obj": paginate(request, events),
        "page_sizes": PAGE_SIZES, "sort": sort, "agents": agents,
        "device_choices": devices.only("pk", "name").order_by("name", "pk"),
        "regions": Region.objects.filter(sites__devices__in=devices).distinct().order_by("name"),
        "sites": Site.objects.filter(devices__in=devices).distinct().order_by("name"),
        "kinds": DeviceAccessEvent.Kind.choices, "sources": LogSource.Kind.choices, "counts": counts,
        "logging_sources": LogSource.objects.filter(is_enabled=True).exists(),
    })


def _operator_changes(request, period):
    params = request.GET.copy()
    params.pop("intervenant", None)
    return filter_changes(change_queryset(request.user).filter(attribution__isnull=False), params, period)


@require_perm("audit.view_operator")
def operator_list(request):
    period = parse_period(request.GET, default="30j")
    events = _operator_events(request, period)
    changes = _operator_changes(request, period)
    operators = visible_operators(request.user)
    selected = int_param(request.GET, "agent")
    team = (request.GET.get("equipe") or "").strip()[:100]
    if selected:
        operators = operators.filter(pk=selected)
    if team:
        operators = operators.filter(team=team)
    work = WorkingHours()

    ev = {r["account__operator"]: r for r in events.filter(account__operator__in=operators)
          .values("account__operator").annotate(
              logins=Count("id", filter=Q(kind="login_success")),
              failures=Count("id", filter=Q(kind="login_failure")))}
    ch = {r["attribution__operator"]: r for r in changes.filter(attribution__operator__in=operators)
          .values("attribution__operator").annotate(
              confirmed=Count("id", filter=Q(attribution__level="confirmed")),
              identified=Count("id", filter=Q(attribution__level="equipment")),
              uncertain=Count("id", filter=Q(attribution__level__in=("correlated", "to_verify", "conflict"))))}
    # Les connexions et les changements peuvent concerner des équipements différents.
    accessed = events.filter(account__operator__in=operators).order_by().values_list(
        "account__operator_id", "device_id", "device__site_id")
    modified = changes.filter(attribution__operator__in=operators).order_by().values_list(
        "attribution__operator_id", "device_id", "device__site_id")
    device_counts = defaultdict(int)
    sites = defaultdict(set)
    for operator_id, _, site_id in accessed.union(modified).iterator():
        device_counts[operator_id] += 1
        if site_id is not None:
            sites[operator_id].add(site_id)
    off = {}
    for op_id, moment in changes.filter(attribution__level="confirmed", attribution__intervention_at__isnull=False,
                                        attribution__operator__in=operators).values_list(
            "attribution__operator", "attribution__intervention_at"):
        if work.is_off_hours(moment):
            off[op_id] = off.get(op_id, 0) + 1
    rows = []
    for op in operators.order_by("display_name"):
        e, c = ev.get(op.pk, {}), ch.get(op.pk, {})
        rows.append({"op": op, "identified": c.get("identified", 0), "logins": e.get("logins", 0), "failures": e.get("failures", 0),
                     "confirmed": c.get("confirmed", 0), "uncertain": c.get("uncertain", 0),
                     "devices": device_counts[op.pk], "sites": len(sites[op.pk]),
                     "off_hours": off.get(op.pk, 0)})
    by_confirmed = sorted([r for r in rows if r["confirmed"]], key=lambda r: -r["confirmed"])[:10]
    by_devices = sorted([r for r in rows if r["devices"]], key=lambda r: -r["devices"])[:10]
    zone_rows = (changes.filter(attribution__level="confirmed", attribution__operator__in=operators)
                 .values("device__site__region__name").annotate(n=Count("id"),
                                                                ops=Count("attribution__operator", distinct=True))
                 .order_by("-n"))
    tz = timezone.get_current_timezone()
    confirmed = changes.filter(attribution__level="confirmed", attribution__intervention_at__isnull=False,
                               attribution__operator__in=operators)
    hours = dict(confirmed.annotate(h=ExtractHour("attribution__intervention_at", tzinfo=tz)).values_list("h")
                 .annotate(n=Count("id")).values_list("h", "n"))
    days = dict(confirmed.annotate(d=ExtractIsoWeekDay("attribution__intervention_at", tzinfo=tz))
                .values_list("d").annotate(n=Count("id")).values_list("d", "n"))
    from dashboard.metrics import WEEKDAY_LABELS

    specs = {
        "op_confirmed": bar([r["op"].display_name for r in by_confirmed], [r["confirmed"] for r in by_confirmed],
                            "Changements confirmés", horizontal=True, unit="changements", category="Intervenant"),
        "op_devices": bar([r["op"].display_name for r in by_devices], [r["devices"] for r in by_devices],
                          "Équipements concernés", horizontal=True, unit="équipements", category="Intervenant"),
        "op_hours": bar([f"{h:02d} h" for h in range(24)], [hours.get(h, 0) for h in range(24)],
                        "Interventions confirmées", unit="interventions", category="Heure"),
        "op_days": bar(WEEKDAY_LABELS, [days.get(d, 0) for d in range(1, 8)], "Interventions confirmées",
                       unit="interventions", category="Jour"),
    }
    devices = scope_queryset(Device.objects.all(), request.user)
    return render(request, "audit/operators.html", {
        "rows": rows, "period": period, "periods": PERIODS, "specs": visible_specs(specs), "zone_rows": zone_rows,
        "sources": LogSource.objects.order_by("name"),
        "logging_sources": LogSource.objects.filter(is_enabled=True).exists(),
        "all_operators": visible_operators(request.user).order_by("display_name"),
        "teams": visible_operators(request.user).exclude(team="").values_list("team", flat=True).distinct().order_by("team"),
        "regions": Region.objects.filter(sites__devices__in=devices).distinct().order_by("name"),
        "device_choices": devices.only("pk", "name").order_by("name", "pk"),
        "sites": Site.objects.filter(devices__in=devices).distinct().order_by("name"),
        "working_hours": work.describe(),
    })


@require_perm("audit.view_operator")
def operator_detail(request, pk):
    operator = get_object_or_404(visible_operators(request.user), pk=pk)
    period = parse_period(request.GET, default="90j")
    events = _operator_events(request, period).filter(account__operator=operator).select_related(
        "device", "device__site", "source").order_by("-occurred_at")
    changes = (_operator_changes(request, period).filter(attribution__operator=operator)
               .order_by("-committed_at"))
    confirmed = changes.filter(attribution__level="confirmed")
    identified = changes.filter(attribution__level="equipment").order_by()
    observed = identified.aggregate(first=Min("observation__at"), last=Max("observation__at"),
        devices=Count("device", distinct=True), sites=Count("device__site", distinct=True),
        regions=Count("device__site__region", distinct=True),
        validated=Count("id", filter=Q(review__status="validated")), total=Count("id"))
    observed["remaining"] = observed["total"] - observed["validated"]
    for key, field in (("hours", ExtractHour), ("days", ExtractIsoWeekDay)):
        observed[key] = identified.annotate(slot=field("observation__at")).values("slot").annotate(
            n=Count("pk")).order_by("slot")
    devices = (confirmed.values("device", "device__name", "device__site__name")
               .annotate(n=Count("id"), last=Max("committed_at")).order_by("-n", "device"))
    tz = timezone.get_current_timezone()
    timed = confirmed.filter(attribution__intervention_at__isnull=False)
    hours = dict(timed.order_by().annotate(h=ExtractHour("attribution__intervention_at", tzinfo=tz)).values_list("h")
                 .annotate(n=Count("id")).values_list("h", "n"))
    level_counts = dict(changes.order_by().values_list("attribution__level").annotate(n=Count("id"))
                        .values_list("attribution__level", "n"))
    justifications = (ChangeReviewTransition.objects.filter(review__version__in=changes)
                      .select_related("review__version__device").order_by("-occurred_at", "-id"))
    specs = {
        "operator_hours": bar([f"{h:02d} h" for h in range(24)], [hours.get(h, 0) for h in range(24)],
                              "Interventions", unit="interventions", category="Heure"),
        "operator_events": stacked(["Connexions réussies", "Connexions échouées", "Commandes de configuration"], [
            ("Événements", [events.filter(kind="login_success").count(), events.filter(kind="login_failure").count(),
                            events.filter(kind="config_command").count()], "primary")], category="Type"),
    }
    from configurations.queries import annotate_local_time, working_condition
    from core.models import PortalSetting
    from dashboard.metrics import _days

    totals = confirmed.aggregate(
        devices=Count("device", distinct=True), sites=Count("device__site", distinct=True),
        regions=Count("device__site__region", distinct=True),
        validated=Count("id", filter=Q(review__status="validated")),
        pending=Count("id", filter=Q(review__isnull=True) | Q(review__status="to_justify")))
    totals["logins"] = events.filter(kind="login_success").count()
    totals["off"] = annotate_local_time(timed, "attribution__intervention_at", "actual").exclude(
        working_condition("actual", PortalSetting.load())).count() if hours else None
    specs["trend"] = bar(*_days(period, confirmed.order_by()), "Confirmées")
    for key, field in (("zones", "device__site__region__name"), ("equipment", "device__name"),
                       ("types", "change_type")):
        rows = confirmed.values(field).annotate(n=Count("id")).order_by("-n", field)[:10]
        labels = dict(changes.model.ChangeType.choices) if key == "types" else {}
        specs[key] = bar([labels.get(r[field], r[field]) or "Inconnu" for r in rows],
                         [r["n"] for r in rows], "Confirmées", horizontal=True)
    capacity = None
    if request.user.has_perm("capacities.details"):
        from capacities.models import Point
        from capacities.stats import impact
        capacity = impact(Point.objects.filter(scan__version__in=confirmed))
    return render(request, "audit/operator_detail.html", {
        "capacity": capacity,
        "totals": totals,
        "observed": observed,
        "operator": operator, "accounts": operator.accounts.all(), "period": period, "periods": PERIODS,
        "events_page": paginate(request, events), "page_sizes": PAGE_SIZES,
        "changes": Paginator(changes, 25).get_page(request.GET.get("modifications")),
        "devices": Paginator(devices, 25).get_page(request.GET.get("parc")),
        "level_counts": level_counts, "justifications": Paginator(justifications, 25).get_page(request.GET.get("decisions")), "specs": visible_specs(specs),
        "change_total": changes.count(),
    })
