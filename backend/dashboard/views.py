from django.template.loader import render_to_string
from django.http import JsonResponse
from django.shortcuts import render

from core.listing import PERIODS
from core.permissions import require_perm

from .charts import dashboard_specs
from .metrics import build_dashboard, filter_choices, latest_tables, recent_activity


def _kpi_payload(kpis):
    return [{"key": k["key"], "value": k["value"], "is_pct": k.get("is_pct", False), "sub": k["sub"]} for k in kpis]


def dashboard(request):
    if not request.user.has_perm("devices.view_device"):
        # Compte sans profil : page d'accueil explicite, sans aucune donnée.
        return render(request, "dashboard/no_role.html")
    data = build_dashboard(request.user, request.GET)
    context = {
        **_panels(request, data),
        **filter_choices(request.user),
        "specs": dashboard_specs(data),
        "periods": PERIODS,
    }
    return render(request, "dashboard/index.html", context)


def _panels(request, data):
    return {
        **data,
        **latest_tables(request.user, data["filters"]),
        "activity": recent_activity(request.user),
        "can_view_changes": request.user.has_perm("configurations.view_configversion"),
    }


@require_perm("devices.view_device")
def dashboard_data(request):
    data = build_dashboard(request.user, request.GET)
    last = data["last_run"]
    context = _panels(request, data)
    return JsonResponse({
        "panels": {name: render_to_string(f"dashboard/_{name}.html", context, request=request)
                   for name in ("state", "summary", "secondary", "collections", "hours", "tables")},
        "generated_at": data["generated_at"].isoformat(),
        "kpis": _kpi_payload(data["kpis_primary"]) + _kpi_payload(data["kpis_secondary"]),
        "specs": dashboard_specs(data),
        "off_hours": data["charts"]["off_hours"],
        "last_run": {"status": last.get_status_display(), "at": last.started_at.isoformat()} if last else None,
        "sources": [{"source": s["source"], "status": s["status"], "text": s["text"]} for s in data["sources"]],
    })
