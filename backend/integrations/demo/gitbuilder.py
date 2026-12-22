"""Construction du dépôt Git bare de démonstration (git fast-import).

Le dépôt est entièrement synthétique et reproductible : mêmes contenus,
mêmes dates, même auteur -> mêmes hashes. Il n'est jamais créé ailleurs
que dans le dossier de démonstration (DEMO_GIT_PATH, exclu de Git).
"""

import os
import shutil
import subprocess
import tempfile

MARKER = "config-portal-demo"
AUTHOR = "Oxidized Demo <oxidized@demo.invalid>"


class DemoRepositoryError(Exception):
    pass


def _env():
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": "/nonexistent",
        "LC_ALL": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
    }


def _git(git_dir, *args, input_bytes=None):
    result = subprocess.run(
        ["git", "-c", f"safe.directory={git_dir}", "--git-dir", git_dir, *args],
        input=input_bytes, capture_output=True, env=_env(), timeout=300, check=False,
    )
    if result.returncode != 0:
        raise DemoRepositoryError(
            f"git {args[0]} a échoué : {result.stderr.decode('utf-8', 'replace')[:300]}"
        )
    return result.stdout.decode("utf-8", "replace").strip()


def _data(payload):
    raw = payload.encode("utf-8")
    return b"data %d\n" % len(raw) + raw + b"\n"


def fast_import_stream(commits):
    chunks = []
    for mark, commit in enumerate(commits, start=1):
        chunks.append(b"commit refs/heads/main\n")
        chunks.append(b"mark :%d\n" % mark)
        stamp = f"{commit.timestamp} +0000".encode()
        chunks.append(b"author " + AUTHOR.encode() + b" " + stamp + b"\n")
        chunks.append(b"committer " + AUTHOR.encode() + b" " + stamp + b"\n")
        chunks.append(_data(commit.message))
        if mark > 1:
            chunks.append(b"from :%d\n" % (mark - 1))
        for operation in commit.operations:
            if operation[0] == "M":
                chunks.append(f"M 100644 inline {operation[1]}\n".encode())
                chunks.append(_data(operation[2]))
            elif operation[0] == "D":
                chunks.append(f"D {operation[1]}\n".encode())
            elif operation[0] == "R":
                chunks.append(f'R "{operation[1]}" "{operation[2]}"\n'.encode())
        chunks.append(b"\n")
    return b"".join(chunks)


def build_repository(path, commits, anchor=""):
    """Crée un dépôt bare à `path` (qui ne doit pas exister). Renvoie HEAD."""
    _git(path, "init", "--bare", "--quiet", "--initial-branch=main", path)
    _git(path, "fast-import", "--quiet", "--date-format=raw", input_bytes=fast_import_stream(commits))
    with open(os.path.join(path, "description"), "w", encoding="utf-8") as handle:
        handle.write(f"{MARKER}\nanchor={anchor}\ngenerator=0.3.1\n")
    return _git(path, "rev-parse", "HEAD")


def _description(path):
    try:
        with open(os.path.join(path, "description"), encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def is_demo_repository(path):
    lines = _description(path)
    return bool(lines) and lines[0].strip() == MARKER


def legacy_history(path):
    """Les dépôts 0.3.0 conservent la répartition temporelle initiale."""
    return is_demo_repository(path) and "generator=0.3.1" not in _description(path)


def read_anchor(path):
    """Date d'ancrage enregistrée dans le dépôt de démonstration (ISO) ou ''."""
    for line in _description(path)[1:]:
        if line.startswith("anchor="):
            return line.split("=", 1)[1].strip()
    return ""


def head_of(path):
    try:
        return _git(path, "rev-parse", "--verify", "--quiet", "HEAD")
    except DemoRepositoryError:
        return None


def ensure_repository(path, commits, reset=False, anchor=""):
    """Crée ou vérifie le dépôt de démonstration. Renvoie (HEAD, action).

    - dépôt absent : créé ;
    - dépôt identique : conservé (idempotence) ;
    - dépôt différent : remplacé seulement avec reset=True et seulement
      s'il porte le marqueur de démonstration.
    """
    path = os.path.abspath(path)
    parent = os.path.dirname(path)
    os.makedirs(parent, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".demo-build-") as tmp:
        candidate = os.path.join(tmp, "configs.git")
        expected = build_repository(candidate, commits, anchor)

        if not os.path.exists(path):
            shutil.move(candidate, path)
            return expected, "créé"
        if not is_demo_repository(path):
            raise DemoRepositoryError(
                f"{path} existe et n'est pas un dépôt de démonstration : refus de le modifier."
            )
        current = head_of(path)
        if current == expected:
            if read_anchor(path) != anchor:
                shutil.copyfile(os.path.join(candidate, "description"),
                                os.path.join(path, "description"))
            return expected, "inchangé"
        if not reset:
            raise DemoRepositoryError(
                "Le dépôt de démonstration existant diffère du jeu de données "
                "(autre date d'ancrage ?). Relancez avec --reset pour le reconstruire."
            )
        shutil.rmtree(path)
        shutil.move(candidate, path)
        return expected, "reconstruit"
