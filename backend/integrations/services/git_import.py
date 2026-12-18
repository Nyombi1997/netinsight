"""Import des métadonnées Git dans les modèles de configurations.

- Premier import : tous les commits depuis la racine.
- Import incrémental : commits postérieurs au curseur (dernier commit
  importé, SourceState.cursor).
- Historique réécrit (curseur absent ou non ancêtre de la tête) :
  anomalie puis réimport complet ; les commits disparus sont marqués
  inaccessibles, jamais supprimés.
- Import par lots transactionnels : le curseur avance avec chaque lot,
  une interruption reprend au dernier lot validé.
- Un commit déjà importé n'est jamais réimporté (aucun doublon).
"""

import hashlib
import logging

from django.db import transaction

from configurations.models import ConfigFile, ConfigVersion, GitCommit
from integrations.models import Source, SourceState, SyncAnomaly

from .common import SourceUnavailable, StepStats
from .gitrepo import is_valid_path

logger = logging.getLogger("integrations.git")

STAGE = Source.GIT
BATCH_SIZE = 200

CHANGE_TYPES = {
    "A": ConfigVersion.ChangeType.ADDED,
    "M": ConfigVersion.ChangeType.MODIFIED,
    "D": ConfigVersion.ChangeType.DELETED,
    "R": ConfigVersion.ChangeType.RENAMED,
}


def _path_fingerprint(path):
    return hashlib.sha256((path or "").encode("utf-8", "replace")).hexdigest()[:16]


class _Batch:
    """État en mémoire d'un lot de commits."""

    def __init__(self):
        self.files = {}
        self.latest = {}
        self.dirty = set()

    def file(self, path, committed_at, stats):
        cf = self.files.get(path)
        if cf is None:
            cf = ConfigFile.objects.filter(path=path).first()
            if cf is None:
                cf = ConfigFile(path=path, is_present=True, first_commit_at=committed_at)
                cf.save()
                stats.created += 1
                stats.details["fichiers_crees"] = stats.details.get("fichiers_crees", 0) + 1
            self.files[path] = cf
        return cf

    def latest_version(self, cf):
        if cf.pk not in self.latest:
            self.latest[cf.pk] = (
                ConfigVersion.objects
                .filter(config_file=cf, commit__is_reachable=True)
                .order_by("-id").first()
            )
        return self.latest[cf.pk]


def _process_commit(info, changes, batch, anomalies, stats):
    commit = GitCommit.objects.create(
        hash=info.hash,
        committed_at=info.committed_at,
        parent_hash=info.parents[0] if info.parents else "",
        files_changed=len(changes),
    )
    for change in changes:
        if change.invalid:
            shown = (change.path or "?")[:80]
            anomalies.add(
                SyncAnomaly.Kind.INVALID_PATH, _path_fingerprint(change.path + change.old_path),
                f"Chemin Git rejeté dans le commit {info.hash[:12]} : {shown!r}.",
                config_path="",
            )
            stats.details["chemins_rejetes"] = stats.details.get("chemins_rejetes", 0) + 1
            continue

        previous_path = ""
        if change.status == "R":
            old = batch.file(change.old_path, info.committed_at, stats)
            cf = batch.file(change.path, info.committed_at, stats)
            previous = batch.latest_version(old)
            previous_path = change.old_path
            old.is_present = False
            batch.dirty.add(old.path)
            if cf.pk != old.pk and cf not in old.lineage():
                cf.renamed_from = old
        else:
            cf = batch.file(change.path, info.committed_at, stats)
            previous = batch.latest_version(cf)

        if change.status == "D":
            cf.is_present = False
            cf.deleted_at = info.committed_at
        else:
            cf.is_present = True
            cf.deleted_at = None
        if cf.first_commit_at is None or info.committed_at < cf.first_commit_at:
            cf.first_commit_at = info.committed_at
        batch.dirty.add(cf.path)

        version = ConfigVersion.objects.create(
            config_file=cf,
            commit=commit,
            committed_at=info.committed_at,
            change_type=CHANGE_TYPES[change.status],
            lines_added=change.added,
            lines_removed=change.removed,
            is_binary=change.binary,
            previous_path=previous_path,
            previous_version=previous,
            previous_commit_hash=previous.commit.hash if previous else "",
        )
        batch.latest[cf.pk] = version
        stats.details["versions_creees"] = stats.details.get("versions_creees", 0) + 1


def import_git(repo, anomalies, now, full=False):
    stats = StepStats()
    stats.details = {"versions_creees": 0, "fichiers_crees": 0}
    repo.validate()

    state, _ = SourceState.objects.get_or_create(source=Source.GIT)
    head = repo.resolve()
    if head is None:
        if GitCommit.objects.exists():
            raise SourceUnavailable(
                f"Référence Git « {repo.ref} » introuvable : données précédentes conservées."
            )
        stats.details["depot_vide"] = True
        return stats

    mode = "complet" if full or not state.cursor else "incrémental"
    since = None if full else (state.cursor or None)
    if since and (not repo.commit_exists(since) or not repo.is_ancestor(since, head)):
        anomalies.add(
            SyncAnomaly.Kind.HISTORY_REWRITTEN, "head",
            f"Le dernier commit importé ({since[:12]}) n'est plus un ancêtre de la tête : "
            "historique réécrit ou référence indisponible. Réimport complet effectué ; "
            "les anciens commits sont conservés comme inaccessibles.",
            severity=SyncAnomaly.Severity.ERROR,
        )
        since = None
        mode = "complet (historique réécrit)"

    if since is None:
        reachable = repo.reachable_hashes(head)
        stale = GitCommit.objects.filter(is_reachable=True).exclude(hash__in=reachable)
        stats.details["commits_inaccessibles"] = stale.update(is_reachable=False)
        (GitCommit.objects.filter(is_reachable=False, hash__in=reachable)
         .update(is_reachable=True))

    commits = repo.list_commits(head, since=since)
    known = set(
        GitCommit.objects.filter(hash__in=[c.hash for c in commits]).values_list("hash", flat=True)
    )
    stats.details["mode"] = mode
    stats.details["commits_lus"] = len(commits)

    for start in range(0, len(commits), BATCH_SIZE):
        chunk = commits[start:start + BATCH_SIZE]
        with transaction.atomic():
            batch = _Batch()
            for info in chunk:
                stats.analysed += 1
                if info.hash in known:
                    stats.unchanged += 1
                    continue
                _process_commit(info, repo.changes(info.hash), batch, anomalies, stats)
            for path in batch.dirty:
                batch.files[path].save()
            state.cursor = chunk[-1].hash
            state.save(update_fields=["cursor"])

    with transaction.atomic():
        present = set()
        for path in repo.tree_paths(head):
            if path is None or not is_valid_path(path):
                continue
            present.add(path)
        missing_in_db = present - set(ConfigFile.objects.filter(path__in=present).values_list("path", flat=True))
        for path in missing_in_db:
            ConfigFile.objects.create(path=path, is_present=True)
            stats.created += 1
        stats.updated += (ConfigFile.objects.filter(is_present=True).exclude(path__in=present)
                          .update(is_present=False))
        stats.updated += (ConfigFile.objects.filter(is_present=False, path__in=present)
                          .update(is_present=True, deleted_at=None))
        state.cursor = head
        state.save(update_fields=["cursor"])

    # Créations = nouveaux fichiers (déjà comptés) + nouvelles versions.
    stats.created += stats.details["versions_creees"]
    stats.details["fichiers_presents"] = len(present)
    stats.details["tete"] = head
    return stats
