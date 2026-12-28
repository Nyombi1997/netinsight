"""Contrat de lecture pour une future source de mesures autorisée."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class Traffic:
    start: datetime
    end: datetime
    inbound: int | None = None
    outbound: int | None = None
    mean: int | None = None
    peak: int | None = None
    percentile95: int | None = None
    saturated: timedelta | None = None

    def usage(self, reference):
        if not reference or self.mean is None:
            return None, None
        return Decimal(self.mean) * 100 / reference, reference - self.mean


class Monitoring(Protocol):
    def measure(self, device_id: int, interface: str, start: datetime, end: datetime) -> Traffic | None: ...
