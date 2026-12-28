"""Connecteur Oxidized (lecture seule de /nodes.json) et import des collectes.

Règles :
- seuls les champs utiles sont extraits ; `vars` (identifiants des
  équipements) est écarté dès la lecture, jamais enregistré ni journalisé ;
- `mtime` est ignoré (peut valoir « unknown ») : les dates de
  modification proviennent de Git ;
- une tentative est enregistrée une seule fois (unicité source + date) ;
- un échec ne remplace jamais la dernière réussite connue.
"""

import logging
from urllib.parse import urlsplit, urlunsplit

import requests

from core.timeutils import parse_datetime_utc
from integrations.models import CollectionResult, OxidizedNode, Source, SyncAnomaly

from .common import (
    IncompleteData,
    IntegrationError,
    SourceNotConfigured,
    SourceUnavailable,
    StepStats,
    clean_ip,
    normalize_name,
    removal_allowed,
    save_if_changed,
    text,
)
from .netbox import build_session

logger = logging.getLogger("integrations.oxidized")

STAGE = Source.OXIDIZED

# Champs lus dans nodes.json. `vars` et `mtime` ne sont volontairement pas lus.
NODE_FIELDS = ("name", "full_name", "ip", "group", "model", "last", "status", "time")

SUCCESS_STATUSES = {"success"}
FAILURE_STATUSES = {
    "no_connection", "timeout", "fail", "failure", "failed", "error",
    "auth_fail", "authentication_failure", "no_auth",
}
PENDING_STATUSES = {"", "never", "pending", "queued"}


def classify_status(raw_status):
    """Résultat normalisé d'un statut Oxidized brut (None = aucune tentative)."""
    status = (raw_status or "").strip().lower()
    if status in PENDING_STATUSES:
        return None
    if status in SUCCESS_STATUSES:
        return CollectionResult.Outcome.SUCCESS
    if status in FAILURE_STATUSES:
        return CollectionResult.Outcome.FAILURE
    return CollectionResult.Outcome.UNKNOWN


class OxidizedClient:
    def __init__(self, base_url, timeout=30, verify=True, session=None):
        if not base_url:
            raise SourceNotConfigured("Oxidized n'est pas configuré (OXIDIZED_URL vide).")
        parts = urlsplit(base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise SourceNotConfigured("OXIDIZED_URL invalide : schéma http(s) et hôte requis.")
        self.url = urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/") + "/nodes.json", "", ""))
        self.timeout = (min(10.0, float(timeout)), float(timeout))
        self.verify = verify
        self.session = session or build_session()

    def __repr__(self):
        return f"OxidizedClient({self.url})"

    def fetch_nodes(self):
        try:
            response = self.session.get(
                self.url, headers={"Accept": "application/json"},
                timeout=self.timeout, verify=self.verify, allow_redirects=False,
            )
        except requests.Timeout:
            raise SourceUnavailable("Oxidized : délai d'attente dépassé sur /nodes.json.") from None
        except requests.RequestException as exc:
            raise SourceUnavailable(f"Oxidized injoignable ({exc.__class__.__name__}).") from None
        if 300 <= response.status_code < 400:
            raise IntegrationError(f"Oxidized a répondu par une redirection (HTTP {response.status_code}).")
        if response.status_code >= 400:
            raise SourceUnavailable(f"Oxidized a répondu HTTP {response.status_code} sur /nodes.json.")
        try:
            data = response.json()
        except ValueError:
            raise IncompleteData("Réponse Oxidized non JSON sur /nodes.json.") from None
        if not isinstance(data, list):
            raise IncompleteData("Format de réponse Oxidized inattendu (liste attendue).")
        self.response_complete = all(isinstance(node, dict) for node in data)
        # Filtrage immédiat : `vars` et tout champ non prévu sont écartés.
        return [
            {key: node.get(key) for key in NODE_FIELDS}
            for node in data
            if isinstance(node, dict)
        ]


def _duration(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, 3) if number >= 0 else None


def parse_node(raw):
    """Données utiles d'un nœud Oxidized, ou None si inexploitable."""
    name = text(raw.get("name"), 255)
    group = text(raw.get("group"), 100)
    full_name = text(raw.get("full_name"), 300) or (f"{group}/{name}" if group and name else name)
    if not full_name:
        return None
    if not name:
        name = full_name.rsplit("/", 1)[-1][:255]

    last = raw.get("last") if isinstance(raw.get("last"), dict) else {}
    started_at = parse_datetime_utc(last.get("start"))
    ended_at = parse_datetime_utc(last.get("end"))
    raw_status = text(last.get("status"), 50) or text(raw.get("status"), 50)
    duration = _duration(last.get("time"))
    if not last and ended_at is None:
        ended_at = parse_datetime_utc(raw.get("time"))
    if duration is None and started_at and ended_at and ended_at >= started_at:
        duration = round((ended_at - started_at).total_seconds(), 3)

    raw_ip = text(raw.get("ip"), 100)
    return {
        "name": name,
        "full_name": full_name,
        "group": group,
        "ip": clean_ip(raw_ip),
        "raw_ip": raw_ip,
        "model": text(raw.get("model"), 100),
        "raw_status": raw_status,
        "outcome": classify_status(raw_status),
        "started_at": started_at,
        "ended_at": ended_at,
        "attempt_at": started_at or ended_at,
        "duration": duration,
    }


def apply_attempt(node, data, now):
    """Valeurs de collecte du nœud après observation d'une tentative.

    Une tentative plus ancienne que la dernière connue ne modifie pas
    l'état courant ; un échec ne touche jamais last_success_at.
    """
    values = {
        "collection_status": node.collection_status,
        "last_attempt_at": node.last_attempt_at,
        "last_attempt_status": node.last_attempt_status,
        "last_duration": node.last_duration,
        "last_success_at": node.last_success_at,
        "last_failure_at": node.last_failure_at,
    }
    attempt_at, outcome = data["attempt_at"], data["outcome"]
    if attempt_at is None or outcome is None:
        if node.last_attempt_at is None:
            values["collection_status"] = OxidizedNode.CollectionStatus.PENDING
        return values

    finished = data["ended_at"] or attempt_at
    if node.last_attempt_at is None or attempt_at >= node.last_attempt_at:
        values.update({
            "collection_status": outcome,
            "last_attempt_at": attempt_at,
            "last_attempt_status": data["raw_status"],
            "last_duration": data["duration"],
        })
    if outcome == CollectionResult.Outcome.SUCCESS:
        if node.last_success_at is None or finished > node.last_success_at:
            values["last_success_at"] = finished
    elif outcome == CollectionResult.Outcome.FAILURE:
        if node.last_failure_at is None or finished > node.last_failure_at:
            values["last_failure_at"] = finished
    return values


def import_oxidized(client, anomalies, now):
    stats = StepStats()
    raw_nodes = client.fetch_nodes()

    existing = {n.full_name: n for n in OxidizedNode.objects.all()}
    previously_present = sum(1 for n in existing.values() if n.is_present)
    seen = set()
    new_results = 0

    for index, raw in enumerate(raw_nodes):
        stats.analysed += 1
        data = parse_node(raw)
        if data is None:
            anomalies.add(
                SyncAnomaly.Kind.INCOMPLETE_DATA, f"node-without-name:{index}",
                "Nœud Oxidized sans nom ignoré.",
            )
            continue
        if data["full_name"] in seen:
            anomalies.add(
                SyncAnomaly.Kind.INCOMPLETE_DATA, f"node-duplicate:{data['full_name']}",
                f"Nœud Oxidized « {data['full_name']} » présent plusieurs fois : seule la première occurrence est utilisée.",
            )
            continue
        seen.add(data["full_name"])

        node = existing.get(data["full_name"])
        if node is None:
            node = OxidizedNode(full_name=data["full_name"], first_seen_at=now)
            existing[data["full_name"]] = node

        if data["raw_ip"] and data["ip"] is None:
            anomalies.add(
                SyncAnomaly.Kind.INCOMPLETE_DATA, f"node-invalid-ip:{data['full_name']}",
                f"Nœud Oxidized « {data['full_name']} » : adresse de collecte non reconnue comme IP.",
                severity=SyncAnomaly.Severity.INFO,
            )
        if data["outcome"] == CollectionResult.Outcome.UNKNOWN:
            anomalies.add(
                SyncAnomaly.Kind.UNKNOWN_STATUS, data["full_name"],
                f"Statut Oxidized inconnu « {data['raw_status']} » pour « {data['full_name']} ».",
            )

        values = {
            "name": data["name"],
            "normalized_name": normalize_name(data["name"]),
            "group": data["group"],
            "ip": data["ip"],
            "model": data["model"],
            "is_present": True,
            "missing_since": None,
            **apply_attempt(node, data, now),
        }
        stats.count(save_if_changed(node, values, always={"last_seen_at": now}))

        if data["attempt_at"] is not None and data["outcome"] is not None:
            _, created = CollectionResult.objects.get_or_create(
                node=node,
                attempt_at=data["attempt_at"],
                defaults={
                    "started_at": data["started_at"],
                    "ended_at": data["ended_at"],
                    "duration": data["duration"],
                    "raw_status": data["raw_status"],
                    "outcome": data["outcome"],
                    "observed_at": now,
                },
            )
            new_results += int(created)

    missing = [n for name, n in existing.items() if n.pk and n.is_present and name not in seen]
    complete = bool(seen) and len(seen) == stats.analysed and getattr(client, "response_complete", True)
    marked_absent = 0
    if missing:
        if complete and removal_allowed(previously_present, len(missing), len(seen)):
            for node in missing:
                node.is_present = False
                node.missing_since = node.missing_since or now
                node.save(update_fields=["is_present", "missing_since"])
                marked_absent += 1
                stats.updated += 1
        else:
            anomalies.add(
                SyncAnomaly.Kind.MASS_REMOVAL_BLOCKED, "oxidized-nodes",
                f"{len(missing)} nœuds absents de la réponse Oxidized n'ont pas été marqués "
                "absents (collecte incomplète ou seuil dépassé).",
                severity=SyncAnomaly.Severity.ERROR,
            )

    stats.details = {
        "noeuds_recus": len(raw_nodes),
        "reponse_complete": complete,
        "nouvelles_collectes": new_results,
        "noeuds_marques_absents": marked_absent,
    }
    return stats
