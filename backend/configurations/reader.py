"""Accès du service web au contenu masqué des versions.

Mode « local » : lecture directe d'un dépôt Git monté en lecture seule.
Mode « remote » : appel du service interne config-reader (le service web
ne monte alors aucun dépôt et ne reçoit aucun secret de connecteur).
Mode « disabled » : consultation indisponible.

Seules des versions enregistrées en base (ConfigVersion) peuvent être
demandées : le hash et le chemin proviennent toujours des modèles,
jamais directement de la requête du navigateur.
"""

import logging

import requests
from django.conf import settings

from core.environment import is_production

from .gitreader import GitBlobReader, ReaderError
from .masking import MAX_LINES, MaskingBlocked, mask_config
from . import readercore

logger = logging.getLogger("configurations.reader")


class ReaderUnavailable(Exception):
    pass


def reader_mode():
    return settings.CONFIG_READER_MODE if settings.CONFIG_READER_MODE in ("local", "remote") else "disabled"


def _local_path():
    if settings.CONFIG_READER_GIT_PATH:
        return settings.CONFIG_READER_GIT_PATH
    if settings.DEMO_MODE and not is_production():
        return settings.DEMO_GIT_PATH
    return ""


class LocalReader:
    def __init__(self, path=None):
        try:
            self.git = GitBlobReader(path or _local_path(), timeout=settings.CONFIG_READER_TIMEOUT)
        except ReaderError as exc:
            raise ReaderUnavailable(str(exc)) from None

    def read(self, commit_hash, path):
        try:
            return readercore.read_masked(self.git, commit_hash, path)
        except ReaderError as exc:
            raise ReaderUnavailable(str(exc)) from None

    def search(self, commit_hash, paths, query, max_results, timeout):
        try:
            return readercore.search(self.git, commit_hash, paths, query, max_results, timeout)
        except ReaderError as exc:
            raise ReaderUnavailable(str(exc)) from None


class RemoteReader:
    def __init__(self):
        if not settings.CONFIG_READER_URL or not settings.CONFIG_READER_TOKEN:
            raise ReaderUnavailable("Service de lecture des configurations non configuré.")
        self.url = settings.CONFIG_READER_URL
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers["Authorization"] = f"Bearer {settings.CONFIG_READER_TOKEN}"

    def _post(self, endpoint, payload, timeout):
        try:
            response = self.session.post(f"{self.url}{endpoint}", json=payload, timeout=timeout,
                                         allow_redirects=False)
        except requests.RequestException as exc:
            logger.warning("Service config-reader injoignable (%s).", exc.__class__.__name__)
            raise ReaderUnavailable("Service de lecture des configurations injoignable.") from None
        if response.status_code == 422:
            raise MaskingBlocked("Restitution bloquée par le service de lecture.")
        if response.status_code != 200:
            raise ReaderUnavailable(f"Service de lecture des configurations en erreur (HTTP {response.status_code}).")
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            return data
        except ValueError:
            raise ReaderUnavailable("Réponse invalide du service de lecture.") from None

    def read(self, commit_hash, path):
        data = self._post("/read", {"commit": commit_hash, "path": path}, settings.CONFIG_READER_TIMEOUT)
        lines = data.get("lines")
        if (not isinstance(lines, list) or len(lines) > MAX_LINES
                or not all(isinstance(x, str) and "\n" not in x and "\r" not in x for x in lines)):
            raise ReaderUnavailable("Réponse invalide du service de lecture.")
        count = data.get("masked_values", 0)
        if not isinstance(count, int) or count < 0:
            raise ReaderUnavailable("Réponse invalide du service de lecture.")
        # Contrôle indépendant de la réponse du service avant restitution.
        document = mask_config(("\n".join(lines) + ("\n" if lines else "")).encode())
        document.masked_values = max(count, document.masked_values)
        return document

    def search(self, commit_hash, paths, query, max_results, timeout):
        data = self._post("/search", {"commit": commit_hash, "paths": paths, "mode": query.mode,
                                      "term": query.term, "max_results": max_results, "timeout": timeout},
                          timeout + 5)
        results, blocked = data.get("results"), data.get("blocked", [])
        authorized = set(paths)
        if (not isinstance(results, list) or len(results) > max_results or not isinstance(blocked, list)
                or any(not isinstance(r, dict) or not isinstance(r.get("path"), str)
                       or r["path"] not in authorized or not isinstance(r.get("line"), int)
                       or r["line"] < 1 or not isinstance(r.get("excerpt"), str) for r in results)):
            raise ReaderUnavailable("Réponse invalide du service de lecture.")
        for item in results:
            excerpt = item["excerpt"]
            if len(excerpt) > readercore.EXCERPT_LENGTH or "\n" in excerpt or "\r" in excerpt:
                raise ReaderUnavailable("Extrait invalide.")
            try:
                item["excerpt"] = mask_config(excerpt.encode()).text
            except MaskingBlocked:
                raise ReaderUnavailable("Extrait non vérifiable.") from None
        return results, bool(data.get("truncated")), blocked


def get_reader():
    mode = reader_mode()
    if mode == "local":
        return LocalReader()
    if mode == "remote":
        return RemoteReader()
    raise ReaderUnavailable("La consultation des configurations n'est pas activée sur ce portail.")


def read_version(version):
    """Document masqué d'une ConfigVersion (exceptions : ReaderUnavailable, MaskingBlocked)."""
    if version.change_type == version.ChangeType.DELETED:
        raise ReaderUnavailable("Cette version correspond à la suppression du fichier.")
    if version.is_binary:
        raise MaskingBlocked("Contenu binaire : restitution bloquée.")
    if not version.commit.is_reachable:
        raise ReaderUnavailable("Cette version n'est plus accessible dans l'historique Git.")
    return get_reader().read(version.commit.hash, version.config_file.path)
