import re
from decimal import Decimal

UNITS = {"bps": 1, "Kbps": 1000, "Mbps": 10**6, "Gbps": 10**9, "Tbps": 10**12}
NA = "Non disponible"


def bps(text, implicit=None):
    match = re.fullmatch(r"(\d{1,18}(?:[.,]\d{1,12})?)\s*([kmgt]?(?:bps)?)", text.strip(), re.I)
    if match:
        number, suffix = match.groups()
        scale = 1000 ** " kmgt".index(suffix[0].lower()) if suffix and suffix.lower() != "bps" else (1 if suffix else implicit)
        if scale:
            value = Decimal(number.replace(",", ".")) * scale
            if value == int(value) and value < 2**63:
                return int(value)


def display(value, unit=""):
    if value is None:
        return NA
    if unit not in UNITS:
        unit = next((k for k in reversed(UNITS) if abs(value) >= UNITS[k]), "bps")
    return format(Decimal(value) / UNITS[unit], "f").replace(".", ",") + " " + unit
