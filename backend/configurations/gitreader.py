"""Lecture en lecture seule du contenu des versions dans un dépôt Git.

Module autonome (sans Django) partagé par le service web (mode local) et
le service interne config-reader. Commandes utilisées : cat-file et grep,
exécutées sans shell, avec configuration système/globale ignorée, hooks
et diff externes désactivés. Seules des références validées sont
acceptées : hash de commit complet et chemin relatif sûr.
"""

import os
import re
import subprocess

HASH_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
MAX_PATH_LENGTH = 500


class ReaderError(Exception):
    """Lecture impossible (message sans détail sensible)."""


def is_valid_path(path):
    if not isinstance(path, str) or not path or len(path) > MAX_PATH_LENGTH:
        return False
    if path.startswith("/") or "\\" in path or ":" in path:
        return False
    if any(ord(char) < 32 or ord(char) == 127 for char in path):
        return False
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    return all(part.lower() != ".git" for part in parts)


def validate_ref(commit_hash, path=None):
    if not isinstance(commit_hash, str) or not HASH_RE.fullmatch(commit_hash):
        raise ReaderError("Référence Git refusée.")
    if path is not None and not is_valid_path(path):
        raise ReaderError("Chemin refusé.")


class GitBlobReader:
    def __init__(self, path, timeout=10):
        if not path:
            raise ReaderError("Dépôt Git de lecture non configuré.")
        path = os.path.realpath(path)
        if not os.path.isdir(path):
            raise ReaderError("Dépôt Git de lecture introuvable.")
        git_dir = os.path.join(path, ".git")
        self.git_dir = git_dir if os.path.isdir(git_dir) else path
        self.timeout = max(0.1, min(float(timeout), 30))

    def _env(self):
        return {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": "/nonexistent",
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_NO_REPLACE_OBJECTS": "1",
        }

    def _run(self, *args, timeout=None, stdin=None):
        command = [
            "git", "-c", f"safe.directory={self.git_dir}", "-c", "core.fsmonitor=false",
            "-c", "core.hooksPath=/dev/null", "-c", "diff.external=", "-c", "grep.fallbackToNoIndex=false",
            "--git-dir", self.git_dir, *args,
        ]
        try:
            return subprocess.run(command, input=stdin, capture_output=True, timeout=min(timeout or self.timeout, self.timeout),
                                  env=self._env(), check=False, shell=False)
        except subprocess.TimeoutExpired:
            raise ReaderError("Délai de lecture du dépôt Git dépassé.") from None
        except OSError:
            raise ReaderError("Lecture du dépôt Git impossible.") from None

    def size(self, commit_hash, path):
        validate_ref(commit_hash, path)
        result = self._run("cat-file", "-s", f"{commit_hash}:{path}")
        if result.returncode != 0:
            raise ReaderError("Version introuvable dans le dépôt Git.")
        try:
            return int(result.stdout.strip())
        except ValueError:
            raise ReaderError("Taille de la version illisible.") from None

    def read(self, commit_hash, path, max_bytes):
        if self.size(commit_hash, path) > max_bytes:
            raise ReaderError("Configuration trop volumineuse pour être affichée.")
        result = self._run("cat-file", "blob", f"{commit_hash}:{path}")
        if result.returncode != 0:
            raise ReaderError("Version introuvable dans le dépôt Git.")
        if len(result.stdout) > max_bytes:
            raise ReaderError("Configuration trop volumineuse.")
        return result.stdout

    def grep_files(self, commit_hash, paths, needle, timeout):
        """Fichiers de `paths` contenant `needle` (texte fixe, sans casse) au commit donné.

        Seuls les noms de fichiers sont lus (option -l) : les lignes brutes
        ne quittent jamais git ; la vérification finale porte sur le
        contenu masqué.
        """
        validate_ref(commit_hash)
        paths = [p for p in paths if is_valid_path(p)]
        if not paths or not needle:
            return []
        result = self._run("--literal-pathspecs", "grep", "--threads=1", "-z", "-l", "-I", "-i", "-F",
                           "--no-color", "-f", "-", commit_hash, "--", *paths,
                           timeout=timeout, stdin=needle.encode("utf-8"))
        if result.returncode not in (0, 1):
            raise ReaderError("Recherche dans le dépôt Git impossible.")
        prefix = f"{commit_hash}:"
        found = []
        for raw in result.stdout.split(b"\0"):
            line = raw.decode("utf-8", "replace")
            if line.startswith(prefix):
                path = line[len(prefix):]
                if path in paths:
                    found.append(path)
        return found
