"""Recherche globale, notifications et paramètres du portail."""

import ipaddress

from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from django.shortcuts import redirect, render
from django.urls import reverse

from audit.models import AuditEvent
from audit.services import log_event
from core.permissions import require_perm, scope_queryset
from devices.models import Device, Region, Site

from .forms import PortalSettingForm
from .models import PortalSetting

MAX_RESULTS = 25


def search(request):
    """Recherche d'équipements, de sites et de régions (tous les profils)."""
    term = (request.POST.get("q") or "").strip()[:100]
    context = {"global_query": term, "term": term}
    if term and request.user.has_perm("devices.view_device"):
        devices = scope_queryset(Device.objects.all(), request.user).select_related("site", "site__region",
                                                                                   "device_type")
        condition = Q(name__icontains=term) | Q(serial__iexact=term)
        try:
            ipaddress.ip_address(term)
            condition |= Q(primary_ip=term) | Q(collection_ip=term)
        except ValueError:
            if term.replace(".", "").isdigit():
                condition |= Q(primary_ip__startswith=term) | Q(collection_ip__startswith=term)
        found = devices.filter(condition).order_by("name")
        context.update({
            "devices": found[:MAX_RESULTS], "device_total": found.count(),
            "sites": Site.objects.filter(name__icontains=term, devices__in=devices).distinct().select_related("region").order_by("name")[:10],
            "regions": Region.objects.filter(name__icontains=term, sites__devices__in=devices).distinct().order_by("name")[:10],
            "can_search_configs": request.user.has_perm("configurations.search_config"),
        })
        if context["device_total"] == 1 and not context["sites"] and not context["regions"]:
            return redirect("devices:detail", pk=found.first().pk)
    return render(request, "core/search.html", context)


def notifications(request):
    """Anomalies en cours, selon les permissions du compte (aucune donnée sensible)."""
    from configurations.queries import change_queryset
    from integrations.models import OxidizedNode, SyncAnomaly, SourceState

    items = []
    user = request.user
    if user.has_perms(["devices.view_device", "capacities.details"]):
        from capacities.models import Point
        from capacities.stats import stock
        from django.utils import timezone
        issues = stock(scope_queryset(Point.objects.all(), user, "device"), timezone.now()).exclude(issue="").count()
        if issues:
            items.append({"title": "Capacités à vérifier", "text": "Anomalies sur le dernier état",
                          "count": issues, "icon": "triangle-alert", "tone": "warning",
                          "url": reverse("capacities") + "?vue=Alertes"})
    if user.has_perm("integrations.view_oxidizednode"):
        failures = scope_queryset(Device.objects.filter(collection_status=Device.CollectionStatus.FAILURE), user).count()
        if failures:
            items.append({"title": "Sauvegardes en échec", "text": "Dernière collecte Oxidized en échec",
                          "count": failures, "icon": "circle-x", "tone": "danger",
                          "url": reverse("devices:backups") + "?statut=failure"})
        never = scope_queryset(Device.objects.filter(in_oxidized=True, last_success_at__isnull=True), user).count()
        if never:
            items.append({"title": "Jamais sauvegardés", "text": "Équipements supervisés sans sauvegarde réussie",
                          "count": never, "icon": "hard-drive", "tone": "warning",
                          "url": reverse("devices:list") + "?jamais_sauvegarde=1"})
    if user.has_perm("integrations.view_syncanomaly"):
        anomalies = scope_queryset(SyncAnomaly.objects.filter(is_open=True), user, "device")
        errors = anomalies.filter(severity="error").count()
        opened = anomalies.count()
        if opened:
            items.append({"title": "Anomalies ouvertes", "text": f"dont {errors} de gravité « erreur »",
                          "count": opened, "icon": "triangle-alert", "tone": "danger" if errors else "warning",
                          "url": reverse("devices:anomalies")})
        failing_sources = SourceState.objects.exclude(last_status="success").exclude(last_status="").count()
        if failing_sources:
            items.append({"title": "Sources en erreur", "text": "NetBox, Oxidized ou Git indisponible",
                          "count": failing_sources, "icon": "unplug", "tone": "danger",
                          "url": reverse("dashboard")})
    if user.has_perm("audit.view_changereview"):
        pending = change_queryset(user).filter(review__status="pending").count()
        if pending and user.has_perm("audit.validate_change"):
            items.append({"title": "Justifications à valider", "text": "En attente de validation",
                          "count": pending, "icon": "hourglass", "tone": "info",
                          "url": reverse("audit:reviews") + "?justification=pending"})
    return JsonResponse({"total": sum(i["count"] for i in items), "items": items})


@require_perm("core.view_portalsetting", "core.change_portalsetting")
def settings_view(request):
    setting = PortalSetting.load()
    form = PortalSettingForm(request.POST or None, instance=setting)
    if request.method == "POST" and form.is_valid():
        before = {"jours": setting.working_days} if setting.pk else {}
        obj = form.save(commit=False)
        obj.updated_by = request.user
        obj.save()
        log_event(AuditEvent.Action.SETTINGS_CHANGE, request=request, object_type="portalsetting", object_id="1",
                  object_repr="Paramètres du portail",
                  details={"avant": before, "jours": obj.working_days,
                           "debut": obj.working_hours_start.strftime("%H:%M"),
                           "fin": obj.working_hours_end.strftime("%H:%M"),
                           "fenetre_correlation": obj.attribution_window_minutes})
        messages.success(request, "Paramètres enregistrés.")
        return redirect("core:settings")
    return render(request, "core/settings.html", {"form": form, "setting": setting})




@require_POST
def activity(request):
    # LoginRequiredMiddleware, CSRF puis renouvellement par SessionMiddleware.
    return HttpResponse(status=204)
