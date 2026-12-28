from collections import Counter, defaultdict
from time import monotonic

from django.db import transaction
from django.db.models import Q
from audit.models import MaintenanceWindow
from configurations.models import ConfigVersion
from configurations.reader import read_version
from core.locks import advisory_lock
from .models import Binding, Point, Rule, Scan
from .parsers import parse

PARSER = "0.5.0-2"
PLUS = ("Activation", "Augmentation", "Réactivation")
MINUS = ("Diminution", "Suppression")


def movement(old, point, initial=False, terminated=False):
    value = point.value
    if point.facts.get("down"):
        return "Suspension", None
    if old is None:
        if initial or value is None:
            return "État initial", None
        return "Activation", value
    if terminated and old.value is not None:
        return "Suppression", -old.value
    if value is None:
        if old.policy and not point.policy and point.facts.get("present"):
            return "Limitation supprimée", None
        return "Capacité indéterminée", None
    if old.value is None:
        if old.operation == "Suspension":
            return "Réactivation", value
        if old.operation == "Suppression":
            return "Activation", value
        return "Identification corrigée", None
    change = value - old.value
    if change:
        return ("Augmentation" if change > 0 else "Diminution"), change
    if old.device_id != point.device_id or old.interface != point.interface:
        return "Migration", 0
    if old.policy != point.policy:
        return "Changement de politique", 0
    if old.rx != point.rx:
        return "Entrée modifiée", 0
    if old.tx != point.tx:
        return "Sortie modifiée", 0
    return "Stable", 0


def active(binding, at):
    return (not binding.start or binding.start <= at) and (not binding.end or binding.end > at)


def analyse(version, ports, bindings, last):
    at, device = version.committed_at, version.device_id
    local = defaultdict(list)
    owners = Counter()
    for b in bindings:
        if active(b, at):
            if b.reference in ("rx", "tx", "sym"):
                owners[b.service] += 1
            if b.device_id == device:
                local[b.interface].append(b)
    seen = set()
    for port, data in ports.items():
        matches = local[port]
        if not matches and not any(k in data for k in ("rx", "tx", "candidate", "issue")):
            continue
        b = matches[0] if len(matches) == 1 else None
        key = f"port:{device}:{port}"
        issue = data.get("issue", "")
        value = None
        rx, tx = data.get("rx"), data.get("tx")
        if not b:
            issue = issue or ("Correspondance ambiguë" if matches else "Service non identifié")
        elif b.reference in ("backup", "internal") or data.get("member"):
            issue = "Membre, secours ou infrastructure"
        elif owners[b.service] != 1:
            issue = "Service potentiellement dupliqué"
        else:
            key = "service:" + b.service
            value = (rx if rx == tx else None) if b.reference == "sym" else data.get(b.reference)
            if data.get("down"):
                value = None
            if issue == "Limitation non résolue ou partagée":
                value = None
            if b.physical and max(rx or 0, tx or 0) > b.physical:
                issue, value = "Dépassement physique", None
            if value is None:
                issue = issue or "Référence indisponible"
        if b:
            data.update(contract=b.contract, physical=b.physical, area=b.area, technology=b.technology)
        data["present"] = True
        p = Point(device_id=device, at=at, interface=port, key=key, rx=rx, tx=tx, facts=data,
                  policy=data["policy"], value=value, issue=issue, service=b.service if b else "",
                  customer=b.customer if b else "", name=b.name if b else data.get("candidate", ""),
                  category=b.category if b else data.get("category", "Non identifié"))
        seen.add(key)
        yield p, False
    for old in last.values():
        if old.device_id != device or old.key in seen or not old.facts.get("present"):
            continue
        if old.key.startswith("service:") and owners[old.service] == 1 and not any(
                b.service == old.service and b.reference in ("rx", "tx", "sym")
                for group in local.values() for b in group):
            continue
        terminated = bool(ports) and old.key.startswith("service:") and any(b.service == old.service and b.device_id == device and b.interface == old.interface
                         and b.terminated and b.end and old.at < b.end <= at for b in bindings)
        yield Point(device_id=device, at=at, interface=old.interface, key=old.key,
                    service=old.service, customer=old.customer, name=old.name, category=old.category,
                    issue="" if terminated else "Absent ou collecte incomplète"), terminated


def run(device=None, dry=False, rebuild=False, batch=100, seconds=None, reader=None):
    report = Counter()
    started = monotonic()
    with advisory_lock("capacities"):
        versions = ConfigVersion.objects.filter(device__isnull=False, commit__is_reachable=True)
        if device:
            versions = versions.filter(device__name=device)
        if not rebuild:
            report["déjà analysées"] = versions.filter(scan__isnull=False).count()
            versions = versions.filter(scan__isnull=True)
        versions = versions.select_related("commit", "config_file", "review", "device__site__region", "attribution").order_by("committed_at", "pk")
        bindings = list(Binding.objects.all())
        rules = {r.pk: r for r in Rule.objects.all()}
        windows = list(MaintenanceWindow.objects.filter(is_active=True)) if any(r.window for r in rules.values()) else []
        last, devices, failed = {}, set(), set()
        loaded = False
        for v in versions.iterator(chunk_size=batch):
            if seconds and monotonic() - started > seconds:
                break
            if v.device_id in failed:
                continue
            try:
                if not loaded:
                    previous = Point.objects.filter(
                        Q(at__lt=v.committed_at) | Q(at=v.committed_at, scan__version_id__lt=v.pk),
                        scan__version__commit__is_reachable=True)
                    last = {p.key: p for p in previous.order_by("key", "-at", "-pk").distinct("key")}
                    known = set(Scan.objects.filter(
                        Q(version__committed_at__lt=v.committed_at) |
                        Q(version__committed_at=v.committed_at, version_id__lt=v.pk),
                        version__commit__is_reachable=True).exclude(issue__contains="non interprétée")
                                .exclude(issue="Fichier absent ou binaire")
                                .values_list("version__device_id", flat=True))
                    loaded = True
                if v.is_binary or v.change_type == "deleted":
                    ports, issue = {}, "Fichier absent ou binaire"
                else:
                    ports, issue = parse((reader or read_version)(v).lines, rules.values())
                initial = v.device_id not in known
                site = v.device.site
                geography = {"site": site.name if site else None,
                             "region": site.region.name if site and site.region else None}
                if rebuild:
                    saved = Point.objects.filter(scan__version=v).values_list("facts", flat=True).first()
                    if saved and "geography" in saved:
                        geography = saved["geography"]
                rows = []
                for p, terminated in analyse(v, ports, bindings, last):
                    p.facts["geography"] = geography
                    old = last.get(p.key)
                    p.before = old.value if old else None
                    p.previous_policy = old.policy if old else ""
                    p.operation, p.delta = movement(old, p, initial, terminated)
                    rule = rules.get(p.facts.get("rule"))
                    if rule and p.delta:
                        alerts = [p.issue] if p.issue else []
                        review = getattr(v, "review", None)
                        actor = getattr(v, "attribution", None)
                        if rule.justification and p.delta < 0 and not getattr(review, "description", ""):
                            alerts.append("Baisse sans justification")
                        if rule.attribution and getattr(actor, "level", None) != "confirmed":
                            alerts.append("Attribution incertaine")
                        if rule.window and windows:
                            region = getattr(v.device.site, "region_id", None)
                            valid = [w for w in windows if w.site_id in (None, v.device.site_id) and
                                     w.region_id in (None, region)]
                            if valid and not any(w.covers(v.committed_at) for w in valid):
                                alerts.append("Commit hors plage")
                        if ((rule.threshold and abs(p.delta) >= rule.threshold) or
                                (rule.percent and p.before and abs(p.delta)*100 >= p.before*rule.percent)):
                            alerts.append("Variation importante")
                        if rule.ticket and p.delta > 0 and not getattr(getattr(v, "review", None), "ticket_reference", ""):
                            alerts.append("Hausse sans ticket")
                        p.issue = " · ".join(alerts)[:180]
                    if p.delta and old:
                        p.facts["directions"] = [k for k in ("rx", "tx") if getattr(old,k) != getattr(p,k)]
                    rows.append(p)
                if not dry:
                    with transaction.atomic():
                        scan, _ = Scan.objects.update_or_create(version=v, defaults=dict(parser=PARSER, issue=issue))
                        scan.point_set.all().delete()
                        for p in rows:
                            p.scan = scan
                        Point.objects.bulk_create(rows, batch_size=batch)
                for p in rows:
                    last[p.key] = p
                    report[p.operation] += 1
                    report["confirmées" if p.value is not None else "incertaines"] += 1
                    report["identifiées"] += bool(p.service)
                report["services détectés"] += len(rows)
                report["versions"] += 1
                report["avertissements"] += bool(issue)
                devices.add(v.device_id)
                if ports:
                    known.add(v.device_id)
            except Exception as exc:
                failed.add(v.device_id)
                report["erreurs " + type(exc).__name__] += 1
        report["équipements"] = len(devices)
    return report
