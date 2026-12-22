"""Contrat des futurs contrôles sur une version déjà masquée et autorisée.

Aucun contrôle actif par défaut. Les résultats ne transportent ni extrait
de configuration ni valeur libre issue du fichier.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from configurations.masking import MaskedDocument


class Verdict(Enum):
    PASS = "conforme"
    FAIL = "non_conforme"
    UNKNOWN = "indéterminé"
    NOT_APPLICABLE = "non_applicable"


class Control(Protocol):
    code: str
    revision: int

    def evaluate(self, lines: tuple[str, ...]) -> Verdict: ...


@dataclass(frozen=True)
class Finding:
    version_id: int
    code: str
    revision: int
    verdict: Verdict


def assess(version_id: int, document: MaskedDocument | None, controls: tuple[Control, ...] = ()):
    """Un contenu bloqué reste indéterminé, y compris en l'absence de preuve."""
    if document is not None and not isinstance(document, MaskedDocument):
        raise TypeError("Document masqué requis.")
    lines = tuple(document.lines) if document is not None else ()
    findings = []
    for control in controls:
        verdict = control.evaluate(lines) if lines else Verdict.UNKNOWN
        if not isinstance(verdict, Verdict):
            raise TypeError("Résultat de contrôle invalide.")
        findings.append(Finding(version_id, control.code, control.revision, verdict))
    return findings
