"""Parseurs stricts. Aucun balayage du corps de configuration."""
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from core.security import redact

HEADER = re.compile(
    rb"## Last commit: ([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}) UTC by "
    rb"([A-Za-z][A-Za-z0-9_.-]{0,63}(?:@[A-Za-z0-9.-]{1,85})?)"
)
SHARED = re.compile(r"^(?:oxidized|root|admin|administrator|backup|shared|noc|system|automation|ansible|netconf|svc|service|readonly|deploy)(?:[._@-]|[0-9]|$)", re.I)


@dataclass(frozen=True)
class Header:
    original: str
    at: datetime

    @property
    def username(self):
        return self.original.lower()


def junos(raw):
    first = raw[:256].split(b"\n", 1)[0].removesuffix(b"\r")
    if not first.startswith(b"## Last commit:"):
        return None
    match = HEADER.fullmatch(first)
    if not match:
        raise ValueError("En-tête invalide")
    original = match[2].decode("ascii")
    if redact(original) != original or re.match(r"(?i)^(?:gh[pousr]_|github_pat_|glpat-|AKIA|xox[baprs]-)", original):
        raise ValueError("Identifiant refusé")
    if "@" in original:
        try:
            validate_email(original)
        except ValidationError:
            raise ValueError("Identifiant invalide") from None
    return Header(original, datetime.strptime(match[1].decode("ascii"), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc))


def is_junos(device):
    platform = device.platform.lower().strip()
    model = device.oxidized_model.lower().strip()
    return (model in {"junos", "juniper"} or platform in {"junos", "juniper junos", "junos os"}
            or (not model and not platform and str(device.manufacturer).lower().startswith("juniper")))


PARSERS = {"junos": (is_junos, junos)}
