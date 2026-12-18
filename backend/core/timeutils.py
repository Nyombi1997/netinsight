"""Conversion des dates des sources externes en datetimes UTC.

Toutes les dates enregistrées par le portail sont des datetimes
« aware » en UTC. Les sources externes renvoient des formats variés :
Oxidized ("2026-12-18 12:58:34 UTC"), NetBox (ISO 8601) et Git
(horodatage Unix). Une valeur absente, vide ou non reconnue donne None :
une date invalide ne doit jamais interrompre une synchronisation.
"""

from datetime import datetime, timezone

_OXIDIZED_FORMATS = (
    "%Y-%m-%d %H:%M:%S %Z",
    "%Y-%m-%d %H:%M:%S %z",
    "%Y-%m-%d %H:%M:%S",
)

_UNKNOWN_VALUES = {"", "unknown", "never", "none", "null", "-"}


def to_utc(value):
    """Convertit un datetime en UTC ; un datetime naïf est supposé UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_datetime_utc(value):
    """Analyse une date Oxidized, ISO 8601 ou un horodatage Unix.

    Renvoie un datetime UTC ou None si la valeur est absente ou invalide.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return to_utc(value)
    if isinstance(value, (int, float)):
        return from_timestamp(value)
    if not isinstance(value, str):
        return None

    text = value.strip()
    if text.lower() in _UNKNOWN_VALUES:
        return None

    for fmt in _OXIDIZED_FORMATS:
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        # %Z accepte "UTC"/"GMT" mais produit un datetime naïf.
        return to_utc(parsed)

    iso = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return to_utc(datetime.fromisoformat(iso))
    except ValueError:
        return None


def from_timestamp(value):
    """Horodatage Unix (secondes) vers datetime UTC, None si invalide."""
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def utcnow():
    return datetime.now(timezone.utc)
