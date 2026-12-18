"""Outils communs aux connecteurs et au moteur de synchronisation."""

import ipaddress
import re
from dataclasses import dataclass, field

from django.conf import settings

from core.security import sanitize_error
from core.timeutils import utcnow
from integrations.models import SyncAnomaly


class IntegrationError(Exception):
    """Erreur d'une source externe. Le message ne contient aucun secret."""


class SourceNotConfigured(IntegrationError):
    pass


class SourceUnavailable(IntegrationError):
    pass


class IncompleteData(IntegrationError):
    pass


_SEPARATORS = re.compile(r"[\s_]+")


def normalize_name(name):
    """Nom normalisé pour le rapprochement : casse, espaces et '_' unifiés."""
    if not name:
        return ""
    text = _SEPARATORS.sub("-", str(name).strip().casefold())
    return text.strip(".-")


def clean_ip(value):
    """Adresse IP sans longueur de préfixe, ou None si invalide."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip().split("/", 1)[0]
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        return None


def text(value, max_length):
    """Chaîne nettoyée et tronquée (None et types inattendus -> '')."""
    if value is None or isinstance(value, (dict, list)):
        return ""
    return str(value).strip()[:max_length]


def nested(data, key):
    """Objet imbriqué (dict) d'une réponse API, ou {} s'il est absent."""
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def positive_int(value):
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


@dataclass
class StepStats:
    analysed: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    details: dict = field(default_factory=dict)

    def count(self, result):
        setattr(self, result, getattr(self, result) + 1)


def save_if_changed(instance, values, always=None):
    """Applique values ; renvoie 'created', 'updated' ou 'unchanged'.

    Les champs de `always` (dates d'observation) sont enregistrés sans
    compter comme une modification.
    """
    always = always or {}
    if instance.pk is None:
        for key, value in {**values, **always}.items():
            setattr(instance, key, value)
        instance.save()
        return "created"

    changed = [key for key, value in values.items() if getattr(instance, key) != value]
    for key, value in {**values, **always}.items():
        setattr(instance, key, value)
    fields = changed + list(always)
    if fields:
        if changed and any(f.name == "updated_at" for f in instance._meta.fields):
            fields.append("updated_at")
        instance.save(update_fields=fields)
    return "updated" if changed else "unchanged"


def removal_allowed(previous_count, missing_count, current_count):
    """Vrai si la disparition d'objets reste sous le seuil de sécurité.

    Une réponse vide n'autorise jamais de retrait.
    """
    if missing_count <= 0 or previous_count == 0:
        return True
    if current_count == 0:
        return False
    return missing_count / previous_count <= settings.SYNC_MAX_REMOVAL_RATIO


class AnomalyCollector:
    """Collecte les anomalies d'une étape puis les enregistre.

    Les anomalies sont dédoublonnées par empreinte. À la fin d'une étape
    réussie, les anomalies ouvertes de cette étape qui n'ont pas été
    observées à nouveau sont marquées résolues. Une étape en échec ne
    résout rien : les dernières informations valides sont conservées.
    """

    def __init__(self, stage, run=None):
        self.stage = stage
        self.run = run
        self.items = {}

    def add(self, kind, fingerprint, message, severity=SyncAnomaly.Severity.WARNING,
            device=None, node=None, config_path=""):
        key = f"{self.stage}:{kind}:{fingerprint}"[:300]
        self.items[key] = {
            "kind": kind,
            "severity": severity,
            "message": sanitize_error(message),
            "device": device,
            "node": node,
            "config_path": (config_path or "")[:500],
        }

    def __len__(self):
        return len(self.items)

    def persist(self, resolve_missing=True):
        now = utcnow()
        existing = {
            a.fingerprint: a
            for a in SyncAnomaly.objects.filter(fingerprint__in=list(self.items))
        }
        for fingerprint, data in self.items.items():
            anomaly = existing.get(fingerprint)
            if anomaly is None:
                SyncAnomaly.objects.create(
                    fingerprint=fingerprint, stage=self.stage, first_seen_at=now,
                    last_seen_at=now, last_run=self.run, **data,
                )
                continue
            if not anomaly.is_open:
                anomaly.first_seen_at = now
                anomaly.occurrences = 0
            for key, value in data.items():
                setattr(anomaly, key, value)
            anomaly.is_open = True
            anomaly.resolved_at = None
            anomaly.last_seen_at = now
            anomaly.occurrences += 1
            anomaly.last_run = self.run
            anomaly.save()

        if resolve_missing:
            (SyncAnomaly.objects
             .filter(stage=self.stage, is_open=True)
             .exclude(fingerprint__in=list(self.items))
             .update(is_open=False, resolved_at=now))


def open_anomaly_count():
    return SyncAnomaly.objects.filter(is_open=True).count()
