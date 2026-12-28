from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import chain
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Sum, Count
from audit.models import AuditEvent
from audit.services import require_audit
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from core.permissions import require_perm, scope_queryset, user_scope
from .exports import export
from .models import Point, Scan
from .stats import coverage_stats, reconcile, transfers, GRANULARITY, GROUPS, chart, groups, stock, stock_series, summary, totals
from .units import display, NA

CHARTS = dict(stock="Évolution du stock confirmé", flows="Ajouts et retraits", net="Variation nette",
              region="Régions", site="Sites", type="Types de service", issues="Capacités à vérifier")
SIZES = (25, 50, 100, 200)
BASE = dict(at="Date Git", operation="Opération", before="Avant", value="Après", delta="Variation",
            issue="Anomalie", category="Type", rx="Entrée", tx="Sortie", policy="Politique",
            previous_policy="Politique précédente", interface="Interface", device__name="Équipement",
            device__site__name="Site", device__site__region__name="Région")
IDENTITY = dict(name="Client", customer="Customer ID", service="Service ID")


def local_date(moment):
    return timezone.localtime(moment).strftime("%d/%m/%Y %H:%M:%S") if moment else NA


def fields(p, unit):
    v = p.scan.version
    a = getattr(v, "attribution", None)
    review = getattr(v, "review", None)
    site = p.device.site
    pct = Decimal(p.delta)*100/p.before if p.before and p.delta is not None else None
    values = dict(at=timezone.localtime(p.at).strftime("%d/%m/%Y %H:%M:%S"), operation=p.operation,
                  issue=p.issue or "—", category=p.category, policy=p.policy, previous_policy=p.previous_policy,
                  interface=p.interface, device__name=p.device.name, device__site__name=site and site.name,
                  device__site__region__name=site and site.region and site.region.name,
                  name=p.name, customer=p.customer, service=p.service, pct=f"{pct:+.2f} %" if pct is not None else NA,
                  agent=a and a.operator and a.operator.display_name, confidence=a and a.get_level_display(),
                  ticket=review and review.ticket_reference, reason=review and review.get_status_display(),
                  source="Validation" if p.service else "Description probable" if p.name else "Non identifié",
                  declared=local_date(getattr(getattr(v, "observation", None), "at", None)), imported=local_date(v.commit.imported_at),
                  detection=NA, area=p.facts.get("area"), technology=p.facts.get("technology"))
    for k in ("before", "value", "delta", "rx", "tx"):
        values[k] = display(getattr(p, k), unit)
    for k in ("physical", "contract", "administrative"):
        values[k] = display(p.facts.get(k), unit)
    for direction in ("rx", "tx"):
        for kind in ("cir", "pir"):
            values[direction+kind] = display(p.facts.get(direction+"_qos", {}).get(kind), unit)
    if "geography" in p.facts:
        for key in ("region","site"):
            values[GROUPS[key]] = p.facts["geography"].get(key)
    return values


def dates(params):
    today = timezone.localdate()
    start = date.fromisoformat(params["du"]) if params.get("du") else today - timedelta(days=29)
    end = date.fromisoformat(params["au"]) if params.get("au") else today
    if not 1900 <= start.year <= end.year <= 2200 or end < start:
        raise ValueError
    return [timezone.make_aware(datetime.combine(d, datetime.min.time())) for d in (start, end+timedelta(days=1))]


@never_cache
@require_GET
@require_perm("devices.view_device")
def capacity_view(request):
    user, params = request.user, request.GET
    detail = user.has_perm("capacities.details")
    identity = detail and user.has_perm("capacities.identities")
    agent = detail and user.has_perm("audit.view_operator")
    try:
        start, end = dates(params)
    except ValueError:
        return HttpResponseBadRequest("Période invalide")
    unit = params.get("unite") if params.get("unite") in ("Mbps", "Gbps") else ""
    grain = params.get("pas") if params.get("pas") in GRANULARITY else "day"
    charts = CHARTS.copy()
    filters = {"region": "Région", "site": "Site", "type": "Type"}
    columns = BASE.copy()
    if detail:
        filters["equipement"] = charts["equipement"] = "Équipement"
        columns.update(pct="Évolution", source="Identification", physical="Physique", contract="Contrat",
                       administrative="Administrative", rxcir="CIR entrée", rxpir="PIR entrée",
                       txcir="CIR sortie", txpir="PIR sortie", declared="Déclaration équipement",
                       imported="Import Git", detection="Détection Oxidized")
    if identity:
        filters.update(client="Customer ID", service="Service ID")
        charts.update(client="Clients", service="Services")
        columns.update(IDENTITY, area="Zone client", technology="Technologie")
    if agent:
        charts["agent"] = "Interventions confirmées"
        columns.update(agent="Intervenant", confidence="Attribution")
    if user.has_perm("audit.view_changereview"):
        columns.update(ticket="Ticket", reason="Justification")
    if any(params.get(k) for k in GROUPS if k not in filters) or params.get("graph","stock") not in charts:
        raise PermissionDenied
    query = scope_queryset(Point.objects.filter(scan__version__commit__is_reachable=True), user, "device")
    from django.db.models import Case, When, F, CharField
    from django.db.models.fields.json import KeyTextTransform
    for key in ("region", "site"):
        query = query.annotate(**{"observed_" + key: Case(
            When(facts__has_key="geography", then=KeyTextTransform(key, F("facts__geography"))),
            default=F(GROUPS[key]), output_field=CharField())})
    applied = {}
    for k in filters:
        if params.get(k):
            applied[GROUPS[k]] = params[k][:150]
    for field, val in list(applied.items()):
        if val == "Zone non identifiée" and field in (GROUPS["region"], GROUPS["site"]):
            applied[field] = None
    if detail and params.get("q"):
        term = params["q"][:100]
        criterion = Q(device__name__icontains=term) | Q(interface__icontains=term)
        if identity:
            criterion |= Q(name__icontains=term) | Q(service__icontains=term)
        query = query.filter(criterion)
    for key in ("region", "site"):
        if GROUPS[key] in applied:
            applied["observed_" + key] = applied.pop(GROUPS[key])
    query = query.filter(**applied)
    current = stock(query, end)
    first = stock(query, start)
    events = query.filter(at__gte=start, at__lt=end)
    scope_events = events
    if params.get("agent"):
        if not agent:
            raise PermissionDenied
        events = events.filter(scan__version__attribution__operator__display_name=params["agent"][:150],
                               scan__version__attribution__level="confirmed")
    initial, state = summary(first), summary(current)
    sums = totals(events)
    limited = applied or params.get("q") or any(user_scope(user))
    crossings = transfers(query, first, scope_events, end) if limited else (0, 0)
    balance = reconcile(initial, state, scope_events, totals(scope_events) if params.get("agent") else sums, crossings)
    uncertain, fleet, failed, excluded = coverage_stats(current, user, start, end, params)
    fleet_pct = f'{100*fleet["analysed"]/fleet["total"]:.1f} %'.replace(".", ",") if fleet["total"] else NA
    denominator = state["services"] + state["pending"]
    coverage = f'{100*state["services"]/denominator:.1f} %'.replace(".", ",") if denominator else NA
    graph = params.get("graph", "stock")
    spec = stock_series(query, start, end, grain) if graph == "stock" else chart(graph, current, events, grain)
    report = params.get("vue", "Mouvements")
    sources = {"Stock": current.exclude(value=None), "Initial": first.exclude(value=None),
               "À vérifier": current.filter(value=None).exclude(operation="Suppression"),
               "Alertes": current.exclude(issue=""), "Anomalies": events.exclude(issue=""), "Mouvements": events.exclude(operation="Stable"),
               "Variation nette": events.exclude(delta=None).exclude(delta=0),
               "Ajouté": events.filter(delta__gt=0), "Retiré": events.filter(delta__lt=0)}
    for op in ("Activation", "Augmentation", "Diminution", "Suppression", "Réactivation"):
        sources[op] = events.filter(operation=op)
    if report not in sources:
        report = "Mouvements"
    source = sources[report]
    metrics = [("Stock", "Capacité configurée confirmée", display(state["total"], unit), "Dernière référence validée par service à la fin de la période"),
               ("Initial", "Stock initial", display(initial["total"], unit), "Stock avant le premier jour sélectionné")]
    for k in ("Activation", "Augmentation", "Diminution", "Suppression", "Variation nette"):
        metrics.append((k, k, display(sums[k], unit) if denominator or initial["services"] else NA,
                        "Ajouts moins retraits confirmés" if k == "Variation nette" else f"Cumul des débits de l’opération « {k} » sur la période"))
    metrics.extend([("Stock","Services actifs",state["services"],"Références confirmées en fin de période"),
                    ("Stock","Clients",state["clients"],"Identifiants clients distincts du stock confirmé"),
                    ("À vérifier","À vérifier",state["pending"],"Observations sans débit confirmé")])
    selected = [k for k in columns if k in params.getlist("col")] or [
        "at","device__name","interface","operation","before","value","delta","issue"]
    if identity and not params.getlist("col"):
        selected.insert(1, "name")
    sort = params.get("tri", "-at")
    if sort.removeprefix("-") not in BASE.keys() | (IDENTITY.keys() if identity else set()):
        sort = "-at"
    rows = source.select_related("device__site__region", "scan__version__commit", "scan__version__review",
                                  "scan__version__observation", "scan__version__attribution__operator").order_by(sort, "-pk")
    group_headers = ["Groupe", "Initial", "Actuel", "Ajouté", "Retiré", "Net", "Clients", "Services", "Interventions", "À vérifier"]
    group_rows = groups(graph, first, current, events, unit) if graph in GROUPS else None
    fmt = params.get("format")
    if fmt:
        if not user.has_perm("capacities.export") or fmt not in ("csv","xlsx"):
            raise PermissionDenied
        require_audit(AuditEvent.Action.EXPORT, request=request, object_type="capacities",
                      message="Export de capacités " + fmt)
        meta = [["Généré",timezone.localtime().isoformat(),"Du",start.date(),"Au",end.date()-timedelta(days=1)],
                ["Périmètre", *[f"{filters[k]} = {params[k]}" for k in filters if params.get(k)],
                 "Intervenant confirmé",params.get("agent","Tous"),"Recherche",params.get("q",""),
                 "Couverture",coverage,"Unité",unit or "Automatique",report]]
        if params.get("groupes") and group_rows is not None:
            meta.append(group_headers)
            body = group_rows
        elif params.get("serie"):
            sets = spec["datasets"]
            meta.append([charts[graph] + " · " + GRANULARITY[grain], *[s["label"] for s in sets]])
            body = zip(spec["labels"], *[[x if x is not None else NA for x in s["data"]] for s in sets])
        else:
            if not detail:
                raise PermissionDenied
            meta.append([columns[k] for k in columns] + ["Capacité confirmée"])
            def records():
                for p in rows.iterator(chunk_size=200):
                    data = fields(p, unit)
                    yield [data[k] or NA for k in columns] + ["Oui" if p.value is not None else "Non"]
            body = records()
        return export(fmt, chain(meta, body))
    size = next((n for n in SIZES if str(n) == params.get("par_page")), 25)
    page = Paginator(rows, size).get_page(params.get("page")) if detail else None
    entries = []
    for p in page or []:
        data = fields(p, unit)
        entries.append((p, [(k, data[k] or NA) for k in selected]))
    scans = scope_queryset(Scan.objects.filter(version__committed_at__gte=start, version__committed_at__lt=end,
                            issue__gt=""),user,"version__device")
    breakdown = []
    if group_rows is not None:
        for row in group_rows:
            links = params.copy()
            links.pop("page", None)
            links[graph] = row[0]
            links["graph"] = {"region": "site", "site": "equipement" if detail else "type",
                              "equipement": "client" if identity else "type", "client": "stock"}.get(graph, "stock")
            breakdown.append((row, "?" + links.urlencode()))
            if len(breakdown) == 100:
                break
    client_card = None
    if identity and params.get("client"):
        client_card = current.select_related("device__site__region", "scan__version__attribution__operator").order_by("-at")[:50]
        for p in client_card:
            p.inbound, p.outbound, p.confirmed = (display(n, unit) for n in (p.rx,p.tx,p.value))
    table_summary = source.aggregate(net=Sum("delta"), volume=Sum("value"), count=Count("scan",distinct=True))
    table_total = display(table_summary["volume" if report in ("Stock","Initial") else "net"], unit)
    context = dict(balance=[(k, display(n, unit)) for k,n in balance.items()],
                   uncertain=display(uncertain,unit), fleet=fleet, fleet_pct=fleet_pct, failed=failed,
                   excluded=excluded, agent=agent, breakdown=breakdown, group_headers=group_headers, client_card=client_card,
                   table_total=table_total, versions=table_summary["count"], metrics=metrics, coverage=coverage, spec=spec, charts=charts, graph=graph, title=charts[graph],
                   grains=GRANULARITY, grain=grain, unit=unit, start=start.date().isoformat(),
                   end=(end.date()-timedelta(days=1)).isoformat(), detail=detail, identity=identity,
                   controls=[(k,v,params.get(k,"")) for k,v in filters.items()], report=report, reports=list(sources),
                   columns=columns, selected=selected, headers=[(k,columns[k],k in BASE or k in IDENTITY) for k in selected],
                   entries=entries, page_obj=page, page_sizes=SIZES, warnings=scans.count(),
                   added=display(sums["Ajouté"] if denominator or initial["services"] else None,unit),
                   removed=display(sums["Retiré"] if denominator or initial["services"] else None,unit))
    template = "panel" if request.resolver_match.view_name == "capacity_poll" else "index"
    return render(request, f"capacities/{template}.html", context)
