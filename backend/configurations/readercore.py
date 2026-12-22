"""Opérations du lecteur de configurations : lecture masquée et recherche.

Sans Django : utilisé en mode local par le service web et par le
service interne config-reader. Toute donnée renvoyée est masquée.
"""

import ipaddress
import re
import time
from dataclasses import dataclass

from .gitreader import ReaderError, validate_ref
from .masking import MAX_BYTES, MaskingBlocked, mask_config

SEARCH_MODES = {
    "texte": "Texte libre",
    "ip": "Adresse IP",
    "client": "Nom ou référence client",
    "vlan": "VLAN",
    "interface": "Interface",
    "description": "Description",
}
MAX_TERM_LENGTH = 100
EXCERPT_LENGTH = 300


class QueryError(ValueError):
    pass


@dataclass(frozen=True)
class SearchQuery:
    mode: str
    term: str
    needle: str          # texte fixe pour la présélection git grep
    pattern: object      # expression appliquée au contenu masqué

    def matches(self, line):
        return bool(self.pattern.search(line))


def build_query(mode, term):
    term = (term or "").strip()
    if mode not in SEARCH_MODES:
        raise QueryError("Type de recherche inconnu.")
    if len(term) > MAX_TERM_LENGTH:
        raise QueryError("Recherche trop longue (100 caractères au maximum).")
    if mode == "vlan":
        if not term.isdecimal() or not 1 <= int(term) <= 4094:
            raise QueryError("Indiquez un numéro de VLAN entre 1 et 4094.")
        n = int(term)
        pattern = re.compile(
            rf"(?i)\bvlan(?:if)?[-_ ]?(?:id\s+)?{n}\b|\bvlan\b.*(?<![\d.]){n}(?![\d.])"
        )
        return SearchQuery(mode, str(n), str(n), pattern)
    if len(term) < 2:
        raise QueryError("Saisissez au moins 2 caractères.")
    if any(ord(c) < 32 for c in term):
        raise QueryError("Caractère de contrôle interdit.")
    escaped = re.escape(term)
    if mode == "ip":
        try:
            address = ipaddress.ip_address(term.split("/")[0])
        except ValueError:
            raise QueryError("Adresse IP invalide.") from None
        text = str(address)
        return SearchQuery(mode, text, text, re.compile(rf"(?<![\w.:]){re.escape(text)}(?![\d])"))
    if mode == "interface":
        return SearchQuery(mode, term, term, re.compile(rf"(?i)^\s*(?:interface|edit|set\s+interfaces)\b.*{escaped}"))
    if mode == "description":
        return SearchQuery(mode, term, term, re.compile(rf"(?i)\b(?:description|descr|alias|comment)\b.*{escaped}"))
    return SearchQuery(mode, term, term, re.compile(rf"(?i){escaped}"))


def read_masked(reader, commit_hash, path):
    """Contenu masqué d'une version (MaskingBlocked si restitution refusée)."""
    validate_ref(commit_hash, path)
    raw = reader.read(commit_hash, path, MAX_BYTES)
    return mask_config(raw)


def search(reader, commit_hash, paths, query, max_results, timeout):
    """Recherche dans le contenu masqué des fichiers au commit donné.

    Renvoie (résultats, tronqué, fichiers bloqués). Chaque résultat :
    {"path", "line", "excerpt"} avec un extrait masqué.
    """
    deadline = time.monotonic() + timeout
    candidates = reader.grep_files(commit_hash, paths, query.needle, timeout)
    results, blocked, truncated = [], [], False
    for path in sorted(candidates):
        if time.monotonic() > deadline:
            truncated = True
            break
        try:
            document = read_masked(reader, commit_hash, path)
        except MaskingBlocked:
            blocked.append(path)
            continue
        except ReaderError:
            blocked.append(path)
            continue
        for number, line in enumerate(document.lines, start=1):
            if time.monotonic() >= deadline:
                return results, True, blocked
            if query.matches(line):
                results.append({"path": path, "line": number, "excerpt": line.strip()[:EXCERPT_LENGTH]})
                if len(results) >= max_results:
                    return results, True, blocked
    return results, truncated, blocked
