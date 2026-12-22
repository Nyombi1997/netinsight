"""Suivi des synchronisations (consultation uniquement : aucun déclenchement depuis le web)."""

from django.shortcuts import get_object_or_404, render

from core.listing import PAGE_SIZES, paginate
from core.permissions import require_perm
from dashboard.metrics import source_states

from .models import SyncRun


@require_perm("integrations.view_syncrun")
def runs(request):
    qs = SyncRun.objects.order_by("-started_at")
    if request.GET.get("statut") in SyncRun.Status.values:
        qs = qs.filter(status=request.GET["statut"])
    return render(request, "integrations/runs.html", {
        "page_obj": paginate(request, qs), "page_sizes": PAGE_SIZES, "sources": source_states(),
        "statuses": SyncRun.Status.choices,
    })


@require_perm("integrations.view_syncrun")
def run_detail(request, pk):
    run = get_object_or_404(SyncRun, pk=pk)
    return render(request, "integrations/run_detail.html", {"run": run, "steps": run.steps.order_by("started_at")})
