"""Lecture sécurisée d'un dépôt Git Oxidized (métadonnées uniquement).

Le dépôt est lu par des commandes Git exécutées sans shell, en lecture
seule : log, rev-parse, diff-tree, ls-tree, merge-base, cat-file.
Aucune commande d'écriture (checkout, reset, fetch, push, gc...) n'est
utilisée. Le contenu des fichiers n'est jamais lu : seules les
statistiques de lignes (numstat) sont extraites.

Protection contre une configuration de dépôt malveillante ou
inattendue : configuration système et globale ignorées, hooks et
fsmonitor désactivés, textconv et diff externes interdits.
"""

import os
import re
import subprocess
from dataclasses import dataclass

from core.security import sanitize_error
from core.timeutils import from_timestamp

from .common import SourceNotConfigured, SourceUnavailable

HASH_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
NUMSTAT_RE = re.compile(r"^(\d+|-)\t(\d+|-)\t(.*)$", re.S)
MAX_PATH_LENGTH = 500


@dataclass(frozen=True)
class CommitInfo:
    hash: str
    parents: tuple
    committed_at: object


@dataclass
class FileChange:
    status: str            # A, M, D, R, T
    path: str              # chemin après le changement
    old_path: str = ""     # chemin d'origine (renommage)
    added: int = 0
    removed: int = 0
    binary: bool = False
    invalid: bool = False  # chemin rejeté


def is_valid_path(path):
    """Chemin relatif sûr : pas d'absolu, de '..', de .git ni de caractère de contrôle."""
    if not path or len(path) > MAX_PATH_LENGTH:
        return False
    if path.startswith("/") or "\\" in path:
        return False
    if any(ord(char) < 32 or ord(char) == 127 for char in path):
        return False
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    return parts[0].lower() != ".git"


def _decode(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


class GitRepository:
    def __init__(self, path, ref="HEAD", timeout=120):
        if not path:
            raise SourceNotConfigured("Dépôt Git non configuré (OXIDIZED_GIT_PATH vide).")
        path = os.path.realpath(path)
        if not os.path.isdir(path):
            raise SourceUnavailable("Dépôt Git introuvable au chemin configuré.")
        git_dir = os.path.join(path, ".git")
        self.git_dir = git_dir if os.path.isdir(git_dir) else path
        if not re.fullmatch(r"[A-Za-z0-9._/^~{}-]{1,200}", ref) or ref.startswith("-"):
            raise SourceNotConfigured("Référence Git invalide (OXIDIZED_GIT_REF).")
        self.ref = ref
        self.timeout = timeout

    def __repr__(self):
        return f"GitRepository({self.git_dir})"

    def _env(self):
        return {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": "/nonexistent",
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_NO_REPLACE_OBJECTS": "1",
        }

    def run(self, *args, check=True):
        command = [
            "git",
            "-c", f"safe.directory={self.git_dir}",
            "-c", "core.fsmonitor=false",
            "-c", "core.hooksPath=/dev/null",
            "-c", "diff.external=",
            "--git-dir", self.git_dir,
            *args,
        ]
        try:
            result = subprocess.run(
                command, capture_output=True, timeout=self.timeout,
                env=self._env(), check=False, shell=False,
            )
        except subprocess.TimeoutExpired:
            raise SourceUnavailable(f"Git : délai dépassé pour « git {args[0]} ».") from None
        except OSError as exc:
            raise SourceUnavailable(f"Git : exécution impossible ({exc.__class__.__name__}).") from None
        if check and result.returncode != 0:
            detail = sanitize_error(_decode(result.stderr[:300]) or "", max_length=200)
            raise SourceUnavailable(f"Git : « git {args[0]} » a échoué (code {result.returncode}). {detail}")
        return result

    def validate(self):
        result = self.run("rev-parse", "--is-bare-repository", check=False)
        if result.returncode != 0:
            raise SourceUnavailable("Le chemin configuré n'est pas un dépôt Git lisible.")

    def resolve(self, ref=None):
        """Hash du commit désigné, ou None si la référence n'existe pas."""
        result = self.run("rev-parse", "--verify", "--quiet", "--end-of-options",
                          f"{ref or self.ref}^{{commit}}", check=False)
        value = (_decode(result.stdout) or "").strip()
        return value if result.returncode == 0 and HASH_RE.match(value) else None

    def commit_exists(self, commit_hash):
        if not HASH_RE.match(commit_hash or ""):
            return False
        return self.run("cat-file", "-e", f"{commit_hash}^{{commit}}", check=False).returncode == 0

    def is_ancestor(self, ancestor, descendant):
        result = self.run("merge-base", "--is-ancestor", ancestor, descendant, check=False)
        if result.returncode in (0, 1):
            return result.returncode == 0
        raise SourceUnavailable("Git : impossible de comparer les révisions.")

    def list_commits(self, head, since=None):
        """Commits de `since` (exclu) à `head`, du plus ancien au plus récent."""
        revision = f"{since}..{head}" if since else head
        output = self.run(
            "log", "--reverse", "--topo-order", "--format=%H%x1f%P%x1f%ct",
            "--end-of-options", revision, "--",
        ).stdout
        commits = []
        for line in (_decode(output) or "").splitlines():
            fields = line.split("\x1f")
            if len(fields) != 3 or not HASH_RE.match(fields[0]):
                continue
            committed_at = from_timestamp(fields[2])
            if committed_at is None:
                continue
            commits.append(CommitInfo(fields[0], tuple(fields[1].split()), committed_at))
        return commits

    def reachable_hashes(self, head):
        output = self.run("rev-list", "--end-of-options", head, "--").stdout
        return set((_decode(output) or "").split())

    def changes(self, commit_hash):
        """Fichiers modifiés par un commit (statut, chemins, lignes +/-)."""
        output = self.run(
            "diff-tree", "-r", "-z", "--root", "--no-commit-id", "-M",
            "--raw", "--numstat", "--no-textconv", "--no-ext-diff",
            "--end-of-options", commit_hash,
        ).stdout
        return parse_diff_tree(output)

    def tree_paths(self, head):
        """Chemins des fichiers présents dans la révision `head`."""
        output = self.run("ls-tree", "-r", "-z", "--name-only", "--end-of-options", head).stdout
        return [_decode(raw) for raw in output.split(b"\x00") if raw]


def parse_diff_tree(output):
    """Analyse la sortie `diff-tree -z --raw --numstat`.

    Les entrées --raw (":<modes> <hashes> <statut>\\0chemin\\0[chemin2\\0]")
    précèdent les entrées --numstat ("ajouts\\tsuppressions\\tchemin\\0", ou
    "ajouts\\tsuppressions\\t\\0ancien\\0nouveau\\0" pour un renommage).
    """
    tokens = output.split(b"\x00")
    index, raw_entries, numstat = 0, [], {}

    def next_path():
        nonlocal index
        value = tokens[index] if index < len(tokens) else b""
        index += 1
        return _decode(value)

    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        if token.startswith(b":"):
            fields = token.decode("ascii", "replace").split()
            status = fields[-1] if fields else "?"
            letter = status[:1]
            first = next_path()
            if letter in ("R", "C"):
                second = next_path()
                raw_entries.append((letter, second, first))
            else:
                raw_entries.append((letter, first, ""))
            continue
        match = NUMSTAT_RE.match(token.decode("utf-8", "replace"))
        if not match:
            continue
        added, removed, path = match.groups()
        if path == "":
            next_path()  # ancien chemin
            path = next_path()
        numstat[path] = (added, removed)

    changes = []
    for letter, path, old_path in raw_entries:
        added, removed = numstat.get(path, ("0", "0")) if path is not None else ("0", "0")
        binary = added == "-" or removed == "-"
        change = FileChange(
            status={"T": "M", "C": "A"}.get(letter, letter),
            path=path or "",
            old_path=old_path or "",
            added=0 if binary else int(added),
            removed=0 if binary else int(removed),
            binary=binary,
        )
        change.invalid = (
            path is None or not is_valid_path(path)
            or (letter in ("R", "C") and (old_path is None or not is_valid_path(old_path)))
            or change.status not in ("A", "M", "D", "R")
        )
        changes.append(change)
    return changes
