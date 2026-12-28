from collections import defaultdict, Counter
from datetime import timedelta
from decimal import Decimal
from django.db.models import Count, Q, Sum, OuterRef, Subquery
from django.db.models.functions import Trunc
from .engine import PLUS, MINUS
from .models import Point
from .units import display

GROUPS = {"region": "device__site__region__name", "site": "device__site__name",
          "equipement": "device__name", "type": "category", "client": "customer", "service": "service"}
AGENT = "scan__version__attribution"
GRANULARITY = dict(hour="Heure", day="Jour", week="Semaine", month="Mois", quarter="Trimestre", year="Année")


def stock(query, end):
    latest = Point.objects.filter(at__lt=end, scan__version__commit__is_reachable=True).order_by(
        "key", "-at", "-pk").distinct("key").values("pk")
    return query.filter(pk__in=latest)


def totals(events):
    sums = events.aggregate(**{op: Sum("delta", filter=Q(operation=op)) for op in PLUS + MINUS})
    result = {k: abs(v or 0) for k, v in sums.items()}
    result["Ajouté"] = sum(result[k] for k in PLUS)
    result["Retiré"] = sum(result[k] for k in MINUS)
    result["Variation nette"] = result["Ajouté"] - result["Retiré"]
    return result


def summary(query):
    return query.aggregate(total=Sum("value"), services=Count("pk", filter=Q(value__isnull=False)),
                           clients=Count("customer", distinct=True, filter=Q(value__isnull=False)),
                           pending=Count("pk", filter=Q(value=None) & ~Q(operation="Suppression")))


def stock_series(query, start, end, grain):
    """Chaque mesure confirmée contribue sur [date, observation suivante[.

    La fin de validité est recherchée avant filtrage géographique pour que les
    sorties du périmètre cessent de contribuer à la courbe après une migration.
    """
    successor = Point.objects.filter(
        Q(at__gt=OuterRef("at")) | Q(at=OuterRef("at"), pk__gt=OuterRef("pk")),
        key=OuterRef("key"), at__lt=end, scan__version__commit__is_reachable=True,
    ).order_by("at", "pk").values("at")[:1]
    intervals = query.filter(
        Q(at__gte=start) | Q(pk__in=stock(query, start).values("pk")),
        at__lt=end, value__isnull=False,
    ).annotate(until=Subquery(successor))
    changes = defaultdict(Counter)
    for a, b, n in intervals.annotate(opened=Trunc("at", grain), closed=Trunc("until", grain)).values_list(
            "opened", "closed", "value").iterator(chunk_size=500):
        changes[max(a, start)].update(total=n, count=1)
        if b and b < end:
            changes[max(b, start)].update(total=-n, count=-1)
    if changes:
        changes[end - timedelta(seconds=1)]
    labels, values = [], []
    balance = Counter()
    for at, diff in sorted(changes.items()):
        balance.update(diff)
        labels.append(at.strftime("%d/%m/%Y %Hh"))
        values.append(balance["total"] if balance["count"] else None)
    return series(labels, {"Stock (bps)": values}, "line")


def chart(kind, current, events, grain):
    if kind in GROUPS:
        field = "observed_" + kind if kind in ("region", "site") else GROUPS[kind]
        rows = current.exclude(value=None).values(field).annotate(n=Sum("value")).order_by("-n", field)[:100]
        return series([r[field] or "Zone non identifiée" for r in rows], {"Capacité (bps)": [r["n"] for r in rows]})
    if kind in ("agent", "issues"):
        if kind == "agent":
            field = AGENT + "__operator__display_name"
            rows = events.filter(scan__version__attribution__level="confirmed").exclude(
                operation__in=["Stable", "État initial"]).values(field).annotate(n=Count("scan", distinct=True))
        else:
            field = "issue"
            rows = current.filter(value=None).exclude(operation="Suppression").values(field).annotate(n=Count("pk"))
        rows = rows.order_by("-n")[:100]
        return series([r[field] or "Inconnu" for r in rows], {"Nombre": [r["n"] for r in rows]})
    rows = events.annotate(slot=Trunc("at", grain)).values("slot").annotate(
        added=Sum("delta", filter=Q(operation__in=PLUS)), removed=Sum("delta", filter=Q(operation__in=MINUS))).order_by("slot")
    data = defaultdict(list)
    labels = []
    for row in rows.iterator():
        labels.append(row["slot"].strftime("%d/%m/%Y %Hh"))
        a, r = row["added"] or 0, -(row["removed"] or 0)
        if kind == "flows":
            data["Ajouté (bps)"].append(a)
            data["Retiré (bps)"].append(r)
        elif kind == "net":
            data["Variation nette (bps)"].append(a-r)
    return series(labels, data)


def series(labels, data, style="bar"):
    return {"type": style, "labels": labels, "datasets": [
        {"label": k, "data": v, "tone": "neutral" if i else "primary"} for i, (k, v) in enumerate(data.items())]}


def impact(query):
    changed = query.exclude(operation__in=("Stable", "État initial"))
    sums = totals(changed)
    metrics = changed.aggregate(
        count=Count("scan", distinct=True), affected=Count("pk"), devices=Count("device", distinct=True),
        regions=Count("device__site__region", distinct=True), clients=Count("customer", distinct=True, filter=~Q(customer="")),
        unreviewed=Count("scan", distinct=True, filter=Q(scan__version__review__isnull=True) | Q(scan__version__review__description="")),
        **{k: Count("pk", filter=Q(operation=k)) for k in PLUS + MINUS})
    rows = list(changed[:50])
    for p in rows:
        p.rates = [display(n) for n in (p.before, p.value, p.delta)]
        p.ratio = f"{Decimal(p.delta)*100/p.before:+.2f} %" if p.before and p.delta is not None else "Non disponible"
    return dict(**metrics,
                added=display(sums["Ajouté"]), removed=display(sums["Retiré"]), net=display(sums["Variation nette"]),
                rows=rows)


def groups(kind, first, current, events, unit):
    """Agrégats de stock séparés des flux, y compris pour les groupes disparus."""
    field = "observed_" + kind if kind in ("region", "site") else GROUPS[kind]
    result = defaultdict(dict)
    for qs, column in ((first, "start"), (current, "end")):
        for row in qs.values(field).annotate(n=Sum("value"), services=Count("value"),
                clients=Count("customer", distinct=True, filter=Q(value__isnull=False)),
                uncertain=Count("pk", filter=Q(value=None) & ~Q(operation="Suppression"))):
            values = result[row[field]]
            values[column] = row["n"]
            if column == "end":
                values.update(services=row["services"], clients=row["clients"], uncertain=row["uncertain"])
    for row in events.values(field).annotate(plus=Sum("delta", filter=Q(delta__gt=0)),
            minus=Sum("delta", filter=Q(delta__lt=0)),
            changes=Count("scan", distinct=True, filter=~Q(operation__in=["Stable", "État initial"]))):
        result[row[field]].update(plus=row["plus"] or 0, minus=-(row["minus"] or 0), changes=row["changes"])
    for name, data in sorted(result.items(), key=lambda pair: -(pair[1].get("end") or 0)):
        a, r = data.get("plus", 0), data.get("minus", 0)
        label = name or ("Zone non identifiée" if kind in ("region", "site") else "Non identifié")
        yield [label, display(data.get("start"), unit), display(data.get("end"), unit),
               display(a, unit), display(r, unit), display(a-r, unit),
               data.get("clients", 0), data.get("services", 0), data.get("changes", 0), data.get("uncertain", 0)]


def transfers(query, first, events, end):
    """Traversées du périmètre, valorisées avant la variation de débit."""
    related = Point.objects.filter(key=OuterRef("key"), scan__version__commit__is_reachable=True)
    previous = related.filter(Q(at__lt=OuterRef("at")) | Q(at=OuterRef("at"), pk__lt=OuterRef("pk")))
    following = related.filter(Q(at__gt=OuterRef("at")) | Q(at=OuterRef("at"), pk__gt=OuterRef("pk")),
                               at__lt=end)
    incoming = events.exclude(before=None).annotate(
        prior=Subquery(previous.order_by("-at","-pk").values("pk")[:1]))
    outgoing = query.filter(Q(pk__in=first.values("pk")) | Q(pk__in=events.values("pk"))).exclude(
        value=None).annotate(after=Subquery(following.order_by("at","pk").values("pk")[:1]))
    return (
        incoming.exclude(prior=None).exclude(prior__in=query.values("pk")).aggregate(n=Sum("before"))["n"] or 0,
        outgoing.exclude(after=None).exclude(after__in=query.values("pk")).aggregate(n=Sum("value"))["n"] or 0,
    )


def reconcile(initial, final, events, sums, crossings=(0, 0)):
    """Distinguer mouvements commerciaux, retours et ruptures de couverture."""
    changes = events.aggregate(
        opening=Sum("value", filter=Q(operation="État initial")),
        corrections=Sum("value", filter=Q(operation="Identification corrigée")),
        paused=Sum("before", filter=Q(operation="Suspension")),
        unknown=Sum("before", filter=Q(operation__in=["Capacité indéterminée", "Limitation supprimée"])),
    )
    result = {
        "Ajouts commerciaux hors réactivations": sums["Activation"] + sums["Augmentation"],
        "Retraits confirmés": -sums["Retiré"],
        "Réactivations": sums["Réactivation"],
        "Entrées de périmètre": crossings[0],
        "Sorties de périmètre": -crossings[1],
        "Suspensions": -(changes["paused"] or 0),
        "États initiaux apparus en période": changes["opening"] or 0,
        "Identifications rétablies": changes["corrections"] or 0,
        "Limites perdues ou indéterminées": -(changes["unknown"] or 0),
    }
    # Un solde de références absentes est nul pour cette égalité comptable
    # uniquement. Le débit inconnu reste NULL dans les indicateurs.
    residual = (final["total"] or 0) - (initial["total"] or 0) - sum(result.values())
    result["Écart de périmètre ou reste à vérifier"] = residual
    return result


def coverage_stats(current, user, start, end, params):
    from django.db.models import F, OuterRef, Subquery
    from django.db.models.functions import Coalesce
    from configurations.models import ConfigVersion
    from core.permissions import scope_queryset
    from devices.models import Device
    from .models import Scan

    # Une seule valeur représentative par observation technique non affectée.
    candidates = current.filter(value=None, service="", facts__present=True).exclude(
        facts__has_key="down").exclude(facts__has_key="member").filter(
        Q(rx=F("tx")) | Q(rx=None) | Q(tx=None))
    pending = current.filter(value=None).exclude(operation="Suppression")
    confirmed = current.exclude(value=None).values("service")
    excluded = (pending.exclude(service="").exclude(service__in=confirmed).values("service").distinct().count()
                + pending.filter(service="").count())
    uncertain = candidates.aggregate(n=Sum(Coalesce("rx", "tx")))["n"]
    devices = scope_queryset(Device.objects.exclude(status=Device.Status.ARCHIVED), user)
    for key in ("region", "site", "equipement"):
        if params.get(key):
            field = GROUPS[key].removeprefix("device__")
            devices = devices.filter(**{field: None if params[key] == "Zone non identifiée" else params[key]})
    latest = ConfigVersion.objects.filter(device=OuterRef("pk"), commit__is_reachable=True,
                                           committed_at__lt=end).order_by("-committed_at", "-pk")
    fleet = devices.annotate(last=Subquery(latest.values("pk")[:1]))
    invalid = Q(issue__contains="non interprétée") | Q(issue__contains="absent ou binaire")
    good = Scan.objects.exclude(invalid).values("version_id")
    counts = fleet.aggregate(total=Count("pk"), analysed=Count("pk", filter=Q(last__in=good)))
    failed = Scan.objects.filter(invalid, version__device__in=devices, version__commit__is_reachable=True,
                                 version__committed_at__gte=start, version__committed_at__lt=end).count()
    return uncertain, counts, failed, excluded
