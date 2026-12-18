import hashlib
import os

from django.test import TestCase

from configurations.models import ConfigFile, ConfigVersion, GitCommit
from core.timeutils import utcnow
from integrations.models import Source, SourceState, SyncAnomaly
from integrations.services.common import SourceNotConfigured, SourceUnavailable
from integrations.services.git_import import import_git
from integrations.services.gitrepo import GitRepository, is_valid_path, parse_diff_tree

from .helpers import WorkRepo, collector, config_lines, database_contains


def snapshot(path):
    """Empreinte du contenu d'un répertoire (chemins, tailles, contenus)."""
    digest = hashlib.sha256()
    for root, dirs, files in sorted(os.walk(path)):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(root, name)
            digest.update(full.encode())
            with open(full, "rb") as handle:
                digest.update(handle.read())
    return digest.hexdigest()


class GitImportTests(TestCase):
    def setUp(self):
        self.repo = WorkRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write("rtr-01", config_lines("rtr-01"))
        self.repo.write("rtr-02", config_lines("rtr-02"))
        self.first = self.repo.commit("import initial")

    def run_import(self, full=False):
        anomalies = collector("git")
        stats = import_git(GitRepository(self.repo.path), anomalies, utcnow(), full=full)
        anomalies.persist()
        return stats

    def test_initial_import_with_multi_file_commit(self):
        self.repo.write("rtr-01", config_lines("rtr-01", extra=2))
        self.repo.write("sw-03", config_lines("sw-03"))
        second = self.repo.commit("deux fichiers")
        stats = self.run_import()

        self.assertEqual(GitCommit.objects.count(), 2)
        self.assertEqual(ConfigFile.objects.count(), 3)
        self.assertEqual(ConfigVersion.objects.count(), 4)
        commit = GitCommit.objects.get(hash=second)
        self.assertEqual(len(commit.hash), 40)
        self.assertEqual(commit.files_changed, 2)
        self.assertEqual(commit.parent_hash, self.first)
        self.assertEqual(commit.committed_at.utcoffset().total_seconds(), 0)

        initial = ConfigVersion.objects.get(commit__hash=self.first, config_file__path="rtr-01")
        self.assertEqual((initial.change_type, initial.lines_added, initial.lines_removed),
                         ("added", 7, 0))
        self.assertIsNone(initial.previous_version)
        modified = ConfigVersion.objects.get(commit=commit, config_file__path="rtr-01")
        self.assertEqual((modified.change_type, modified.lines_added), ("modified", 2))
        self.assertEqual(modified.previous_version, initial)
        self.assertEqual(modified.previous_commit_hash, self.first)
        self.assertEqual(stats.details["mode"], "complet")
        self.assertEqual(SourceState.objects.get(source=Source.GIT).cursor, second)

    def test_incremental_import_and_no_duplicates(self):
        self.run_import()
        stats = self.run_import()
        self.assertEqual((stats.analysed, stats.created), (0, 0))
        self.assertEqual(ConfigVersion.objects.count(), 2)

        self.repo.write("rtr-02", config_lines("rtr-02", extra=1))
        self.repo.commit()
        stats = self.run_import()
        self.assertEqual(stats.details["mode"], "incrémental")
        self.assertEqual(stats.analysed, 1)
        self.assertEqual(ConfigVersion.objects.count(), 3)

        # Réimport complet : rien n'est dupliqué.
        stats = self.run_import(full=True)
        self.assertEqual(stats.analysed, 2)
        self.assertEqual(stats.unchanged, 2)
        self.assertEqual(ConfigVersion.objects.count(), 3)
        self.assertEqual(GitCommit.objects.count(), 2)

    def test_renamed_file_keeps_history(self):
        self.repo.write("rtr-01", config_lines("rtr-01", extra=1))
        self.repo.commit()
        self.repo.move("rtr-01", "rtr-01-nouveau")
        rename = self.repo.commit("renommage")
        self.run_import()

        old = ConfigFile.objects.get(path="rtr-01")
        new = ConfigFile.objects.get(path="rtr-01-nouveau")
        self.assertFalse(old.is_present)
        self.assertIsNone(old.deleted_at)
        self.assertTrue(new.is_present)
        self.assertEqual(new.renamed_from, old)
        self.assertEqual([f.path for f in new.lineage()], ["rtr-01-nouveau", "rtr-01"])
        version = ConfigVersion.objects.get(commit__hash=rename)
        self.assertEqual(version.change_type, "renamed")
        self.assertEqual(version.previous_path, "rtr-01")
        self.assertEqual(version.previous_version.config_file, old)

    def test_deleted_file(self):
        self.repo.remove("rtr-02")
        deletion = self.repo.commit("suppression")
        self.run_import()
        cf = ConfigFile.objects.get(path="rtr-02")
        self.assertFalse(cf.is_present)
        self.assertIsNotNone(cf.deleted_at)
        version = ConfigVersion.objects.get(commit__hash=deletion)
        self.assertEqual((version.change_type, version.lines_removed), ("deleted", 7))

        # Fichier recréé plus tard : même historique, de nouveau présent.
        self.repo.write("rtr-02", config_lines("rtr-02"))
        self.repo.commit()
        self.run_import()
        cf.refresh_from_db()
        self.assertTrue(cf.is_present)
        self.assertIsNone(cf.deleted_at)
        self.assertEqual(ConfigFile.objects.filter(path="rtr-02").count(), 1)

    def test_rewritten_history_is_detected(self):
        self.repo.write("rtr-01", config_lines("rtr-01", extra=3))
        lost = self.repo.commit("sera réécrit")
        self.run_import()
        self.repo.git("reset", "-q", "--hard", self.first)
        self.repo.write("rtr-02", config_lines("rtr-02", extra=4))
        replacement = self.repo.commit("nouvelle histoire")

        stats = self.run_import()
        self.assertIn("réécrit", stats.details["mode"])
        self.assertTrue(SyncAnomaly.objects.filter(kind=SyncAnomaly.Kind.HISTORY_REWRITTEN,
                                                   is_open=True).exists())
        self.assertFalse(GitCommit.objects.get(hash=lost).is_reachable)
        self.assertTrue(GitCommit.objects.get(hash=replacement).is_reachable)
        self.assertEqual(SourceState.objects.get(source=Source.GIT).cursor, replacement)

        # Synchronisation suivante normale : l'anomalie est résolue.
        self.run_import()
        self.assertFalse(SyncAnomaly.objects.filter(kind=SyncAnomaly.Kind.HISTORY_REWRITTEN,
                                                    is_open=True).exists())

    def test_configuration_content_is_never_stored(self):
        self.run_import()
        self.assertFalse(database_contains("CONTENU-CONFIG-SECRET-XYZ"))
        self.assertFalse(database_contains("snmp-server"))

    def test_source_repository_is_not_modified(self):
        before = snapshot(os.path.join(self.repo.path, ".git"))
        self.run_import()
        self.run_import(full=True)
        self.assertEqual(before, snapshot(os.path.join(self.repo.path, ".git")))

    def test_subdirectory_paths_are_supported(self):
        self.repo.write("nord/rtr-09", config_lines("rtr-09"))
        self.repo.commit()
        self.run_import()
        self.assertTrue(ConfigFile.objects.filter(path="nord/rtr-09", is_present=True).exists())


class GitRepositoryTests(TestCase):
    def test_missing_or_unconfigured_repository(self):
        with self.assertRaises(SourceNotConfigured):
            GitRepository("")
        with self.assertRaises(SourceUnavailable):
            GitRepository("/chemin/inexistant/configs.git")

    def test_invalid_reference_is_refused(self):
        repo = WorkRepo()
        self.addCleanup(repo.cleanup)
        with self.assertRaises(SourceNotConfigured):
            GitRepository(repo.path, ref="--output=/tmp/x")
        with self.assertRaises(SourceNotConfigured):
            GitRepository(repo.path, ref="HEAD; rm -rf /")

    def test_empty_repository(self):
        repo = WorkRepo()
        self.addCleanup(repo.cleanup)
        stats = import_git(GitRepository(repo.path), collector("git"), utcnow())
        self.assertTrue(stats.details["depot_vide"])

    def test_bare_repository_from_fast_import(self):
        from integrations.demo.dataset import DemoCommit
        from integrations.demo.gitbuilder import build_repository

        repo = WorkRepo()
        self.addCleanup(repo.cleanup)
        bare = os.path.join(repo.tmp, "configs.git")
        commits = [
            DemoCommit(1764000000, "init", [("M", "a", "x\ny\n"), ("M", "b", "z\n")]),
            DemoCommit(1764003600, "maj", [("M", "a", "x\ny\nw\n"), ("R", "b", "c")]),
        ]
        head = build_repository(bare, commits)
        reader = GitRepository(bare)
        self.assertEqual(reader.resolve(), head)
        self.assertEqual(sorted(reader.tree_paths(head)), ["a", "c"])
        changes = {c.path: c for c in reader.changes(head)}
        self.assertEqual((changes["a"].status, changes["a"].added), ("M", 1))
        self.assertEqual((changes["c"].status, changes["c"].old_path), ("R", "b"))


class PathValidationTests(TestCase):
    def test_valid_and_invalid_paths(self):
        for path in ("rtr-01", "nord/rtr-01", "RTR_01.cfg"):
            self.assertTrue(is_valid_path(path), path)
        for path in ("", "/etc/passwd", "../x", "a/../b", ".git/config", "a//b", "a\nb",
                     "a\\b", "x" * 501, "./a"):
            self.assertFalse(is_valid_path(path), repr(path))

    def test_parse_diff_tree_with_rename_binary_and_invalid_path(self):
        raw = (
            b":100644 100644 aaa bbb M\x00rtr-01\x00"
            b":100644 100644 aaa bbb R095\x00ancien\x00nouveau\x00"
            b":100644 100644 aaa bbb A\x00../evasion\x00"
            b":100644 100644 aaa bbb A\x00image.bin\x00"
            b"3\t1\trtr-01\x00"
            b"2\t2\t\x00ancien\x00nouveau\x00"
            b"1\t0\t../evasion\x00"
            b"-\t-\timage.bin\x00"
        )
        changes = {c.path: c for c in parse_diff_tree(raw)}
        self.assertEqual((changes["rtr-01"].added, changes["rtr-01"].removed), (3, 1))
        self.assertEqual((changes["nouveau"].status, changes["nouveau"].old_path), ("R", "ancien"))
        self.assertEqual(changes["nouveau"].added, 2)
        self.assertTrue(changes["../evasion"].invalid)
        self.assertTrue(changes["image.bin"].binary)
        self.assertFalse(changes["image.bin"].invalid)
