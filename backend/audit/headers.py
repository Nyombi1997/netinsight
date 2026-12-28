"""Parseurs stricts. Aucun balayage du corps de configuration."""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from core.security import redact

HEADER = re.compile(
    rb"## Last commit: ([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}) ([A-Z]{3,4}) by "
    rb"([A-Za-z][A-Za-z0-9_.-]{0,63}(?:@[A-Za-z0-9.-]{1,85})?)"
)
# Fuseaux sans ambiguïté seulement. Un fuseau inconnu rend l'en-tête invalide.
ZONES = {"UTC": 0, "GMT": 0, "WAT": 1, "CAT": 2}
PREFIX = b"## Last commit:"
CISCO_PREFIX = b"! Last configuration change at "
CISCO_HEADER = re.compile(
    rb"! Last configuration change at ([0-9]{2}:[0-9]{2}:[0-9]{2}) ([A-Za-z][A-Za-z0-9_-]{0,15}) "
    rb"([A-Z][a-z]{2} [A-Z][a-z]{2} {1,2}[0-9]{1,2} [0-9]{4}) by "
    rb"([A-Za-z][A-Za-z0-9_.-]{0,63}(?:@[A-Za-z0-9.-]{1,85})?)"
)
CLOCK = re.compile(rb"^clock timezone ([A-Za-z][A-Za-z0-9_-]{0,15}) (-?[0-9]{1,2})(?: ([0-9]{1,2}))?\r?$", re.M)
MAX_PREAMBLE = 64 * 1024
SHARED = re.compile(r"^(?:oxidized|root|admin|administrator|backup|shared|noc|system|automation|ansible|netconf|svc|service|readonly|deploy)(?:[._@-]|[0-9]|$)", re.I)


@dataclass(frozen=True)
class Header:
    original: str
    at: datetime
    zone: str = field(default="UTC", compare=False)

    @property
    def username(self):
        return self.original.lower()


def _header_line(raw, prefix, comment):
    """En-tête, éventuellement précédé des commentaires d'Oxidized (matériel, licences).

    La première ligne qui n'est ni vide ni un commentaire arrête la recherche :
    le corps de la configuration et les bannières ne sont jamais parcourus.
    """
    for line in raw[:MAX_PREAMBLE].split(b"\n"):
        if line.startswith(prefix):
            return line[:256].removesuffix(b"\r")
        if line.strip() and not line.startswith(comment):
            return None
    return None


def _header(original, text, pattern, zone, minutes):
    if redact(original) != original or re.match(r"(?i)^(?:gh[pousr]_|github_pat_|glpat-|AKIA|xox[baprs]-)", original):
        raise ValueError("Identifiant refusé")
    if "@" in original:
        try:
            validate_email(original)
        except ValidationError:
            raise ValueError("Identifiant invalide") from None
    local = datetime.strptime(text, pattern)
    return Header(original, (local - timedelta(minutes=minutes)).replace(tzinfo=timezone.utc), zone)


def junos(raw):
    first = _header_line(raw, PREFIX, b"#")
    if first is None:
        return None
    match = HEADER.fullmatch(first)
    if not match:
        raise ValueError("En-tête invalide")
    date, zone, original = (part.decode("ascii") for part in match.groups())
    if zone not in ZONES:
        raise ValueError("Fuseau inconnu")
    return _header(original, date, "%Y-%m-%d %H:%M:%S", zone, ZONES[zone] * 60)


def cisco(raw):
    """IOS et IOS-XE. Le nom du fuseau est libre : son décalage est lu dans « clock timezone »."""
    first = _header_line(raw, CISCO_PREFIX, b"!")
    if first is None or b" by " not in first:   # modification sans auteur, au démarrage
        return None
    match = CISCO_HEADER.fullmatch(first)
    if not match:
        raise ValueError("En-tête invalide")
    hour, zone, date, original = (part.decode("ascii") for part in match.groups())
    declared = {int(h) * 60 + (-1 if h.startswith(b"-") else 1) * int(m or 0)
                for name, h, m in CLOCK.findall(raw) if name.decode("ascii") == zone}
    if len(declared) > 1 or (not declared and zone not in ZONES):
        raise ValueError("Fuseau inconnu")
    minutes = declared.pop() if declared else ZONES[zone] * 60
    if abs(minutes) > 14 * 60:
        raise ValueError("Fuseau invalide")
    return _header(original, f"{' '.join(date.split())} {hour}", "%a %b %d %Y %H:%M:%S", zone, minutes)


def is_junos(device):
    platform = device.platform.lower().strip()
    model = device.oxidized_model.lower().strip()
    return (model in {"junos", "juniper"} or platform in {"junos", "juniper junos", "junos os"}
            or (not model and not platform and str(device.manufacturer).lower().startswith("juniper")))


def is_cisco(device):
    platform = device.platform.lower().strip()
    model = device.oxidized_model.lower().strip()
    return (model in {"ios", "iosxe"} or
            (not model and platform in {"ios", "ios-xe", "iosxe", "cisco ios", "cisco ios-xe", "cisco ios xe"}) or
            (not model and not platform and str(device.manufacturer).lower().startswith("cisco")))


PARSERS = {"junos": (is_junos, junos), "cisco": (is_cisco, cisco)}
