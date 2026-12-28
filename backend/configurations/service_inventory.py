"""Inventaire des services clients de plusieurs équipements.

Calculé à la demande sur la dernière version masquée de chaque
équipement. Rien n'est enregistré en base : le résultat de l'analyse
reste en mémoire du processus web, par version (une version Git ne
change jamais). La lecture s'arrête au délai maximum ; les équipements
restants sont signalés et lus au chargement suivant.
"""

import time
from dataclasses import dataclass, field

from django.conf import settings
from django.core.cache import cache

from .masking import MaskingBlocked
from .models import ConfigVersion
from .reader import ReaderUnavailable, read_version
from .services import CHECKS, checks, cid_counts, read_services

CACHE_SECONDS = 3600
MAX_CONSECUTIVE_ERRORS = 3
MAX_TEXT_RESULTS = 200

SORTS = {
    "client": lambda r: r.service.name.lower(),
    "equipement": lambda r: r.device.name.lower(),
    "site": lambda r: r.service.site.lower() or None,
    "type": lambda r: r.service.kind.lower() or None,
    "vendu": lambda r: r.service.sold,
    "limite": lambda r: r.service.limit,
    "controles": lambda r: len(r.checks),
}


@dataclass
class ServiceRow:
    device: object
    version: object
    service: object
    checks: list = field(default_factory=list)

    @property
    def check_labels(self):
        return [CHECKS[key] for key in self.checks]


@dataclass
class Inventory:
    rows: list = field(default_factory=list)
    devices: int = 0          # équipements analysés
    failed: int = 0           # lecture ou masquage impossible
    pending: int = 0          # non lus dans le délai


def version_services(version, document=None):
    """Services d'une version. Exceptions : ReaderUnavailable, MaskingBlocked."""
    key = f"client-services:{version.pk}:{version.commit.hash}"
    services = cache.get(key)
    if services is None:
        services = read_services((document or read_version(version)).lines)
        cache.set(key, services, CACHE_SECONDS)
    return services


def build_rows(items):
    """items : [(équipement, version, services)]. Doublons de CID sur les services actifs."""
    counts = cid_counts(s for _d, _v, services in items for s in services if s.active)
    return [ServiceRow(device, version, s, checks(s, counts))
            for device, version, services in items for s in services]


def load_inventory(devices):
    versions = (ConfigVersion.objects.filter(device__in=devices, commit__is_reachable=True)
                .select_related("device", "device__site", "commit", "config_file")
                .order_by("device_id", "-committed_at", "-pk").distinct("device_id"))
    versions = [v for v in versions if v.change_type != ConfigVersion.ChangeType.DELETED]
    deadline = time.monotonic() + settings.CONFIG_SEARCH_TIMEOUT
    inventory, items, errors = Inventory(), [], 0
    for index, version in enumerate(versions):
        if time.monotonic() > deadline or errors >= MAX_CONSECUTIVE_ERRORS:
            inventory.pending = len(versions) - index
            break
        try:
            items.append((version.device, version, version_services(version)))
            errors = 0
        except MaskingBlocked:
            inventory.failed += 1
            errors = 0
        except ReaderUnavailable:
            inventory.failed += 1
            errors += 1
    inventory.devices = len(items)
    inventory.rows = build_rows(items)
    return inventory


def filter_rows(rows, params):
    state, check, device = params.get("etat"), params.get("controle"), params.get("equipement")
    if state in ("actif", "desactive"):
        rows = [r for r in rows if r.service.active == (state == "actif")]
    if check == "tous":
        rows = [r for r in rows if r.checks]
    elif check in CHECKS:
        rows = [r for r in rows if check in r.checks]
    if device:
        rows = [r for r in rows if str(r.device.pk) == device]
    if params.get("type"):
        rows = [r for r in rows if r.service.kind == params["type"]]
    return rows


def search_rows(rows, term):
    term = term.lower()
    return [r for r in rows if any(term in value.lower() for value in (
        r.service.name, r.service.reference, r.service.port, r.service.site, r.service.kind))
        or term == r.service.vlan]


def sort_rows(rows, requested, default="client"):
    """Tri stable sur liste blanche, valeurs absentes en dernier."""
    key = (requested or default).lstrip("-")
    if key not in SORTS:
        requested, key = default, default
    value = SORTS[key]
    ordered = sorted(rows, key=lambda r: (r.service.name.lower(), r.device.name.lower(), r.service.line))
    known = [r for r in ordered if value(r) is not None]
    missing = [r for r in ordered if value(r) is None]
    known.sort(key=value, reverse=(requested or "").startswith("-"))
    return known + missing
