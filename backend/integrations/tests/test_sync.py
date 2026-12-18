from io import StringIO

import psycopg
import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings

from configurations.models import ConfigFile, ConfigVersion, GitCommit
from core.locks import lock_key
from devices.models import Device, Site
from integrations.models import (
    CollectionResult,
    OxidizedNode,
    SourceMatch,
    SourceState,
    SyncAnomaly,
    SyncRun,
)
from integrations.services.sync import (
    LOCK_NAME,
    Connectors,
    SyncAlreadyRunning,
    SyncRefused,
    _Unavailable,
    format_report,
    run_sync,
)

from .helpers import CANARY, TOKEN, FakeSources, WorkRepo, config_lines, database_contains, nb_device, ox_node

NO_INTEGRATIONS = dict(DEMO_MODE=False, NETBOX_URL="", NETBOX_TOKEN="", OXIDIZED_URL="",
                       OXIDIZED_GIT_PATH="", APP_ENV="development")


class SyncScenarioMixin:
    def setUp(self):
        super().setUp()
        self.repo = WorkRepo()
        self.addCleanup(self.repo.cleanup)
        for name in ("rtr-01", "rtr-02", "orphelin"):
            self.repo.write(name, config_lines(name))
        self.repo.commit("initial")
        self.sources = FakeSources(
            devices=[nb_device(1, "rtr-01", "192.0.2.1"), nb_device(2, "rtr-02", "192.0.2.2"),
                     nb_device(3, "sw-03"), nb_device(4, "sw-04"), nb_device(5, "sw-05")],
            nodes=[ox_node("rtr-01", "192.0.2.1"), ox_node("rtr-02", "192.0.2.2"),
                   ox_node("rtr-09", "192.0.2.9", status="no_connection")],
        )

    def sync(self, **kwargs):
        return run_sync(self.sources.connectors(self.repo.path), **kwargs)

    def counts(self):
        models = (Device, Site, OxidizedNode, CollectionResult, SourceMatch, GitCommit,
                  ConfigFile, ConfigVersion, SyncRun, SyncAnomaly, SourceState)
        return {m.__name__: m.objects.count() for m in models}


class SyncEngineTests(SyncScenarioMixin, TestCase):
    def test_full_sync_report(self):
        report = self.sync()
        self.assertEqual(report.status, SyncRun.Status.SUCCESS)
        self.assertEqual([s.source for s in report.steps], ["netbox", "oxidized", "git", "matching"])
        self.assertEqual(Device.objects.filter(netbox_id__isnull=False).count(), 5)
        run = SyncRun.objects.get()
        self.assertEqual(run.status, "success")
        self.assertIsNotNone(run.finished_at)
        self.assertGreaterEqual(run.duration, 0)
        self.assertEqual(run.steps.count(), 4)
        self.assertGreater(run.created, 0)

        rtr1 = Device.objects.get(netbox_id=1)
        self.assertEqual(rtr1.status, Device.Status.SUCCESS)
        self.assertTrue(rtr1.in_git)
        self.assertEqual(rtr1.version_count, 1)
        self.assertEqual(rtr1.lines_added_total, 7)
        self.assertIsNotNone(rtr1.last_change_at)
        self.assertEqual(Device.objects.get(netbox_id=3).status, Device.Status.UNMONITORED)
        self.assertEqual(Device.objects.get(source_key="oxidized:rtr-09").status,
                         Device.Status.UNREFERENCED)
        kinds = set(SyncAnomaly.objects.filter(is_open=True).values_list("kind", flat=True))
        self.assertIn(SyncAnomaly.Kind.ORPHAN_HISTORY, kinds)
        self.assertIn(SyncAnomaly.Kind.MISSING_CONFIG, kinds)
        text = format_report(report)
        self.assertIn("NetBox", text)
        self.assertNotIn(TOKEN, text)

    def test_second_sync_is_idempotent(self):
        self.sync()
        before = self.counts()
        report = self.sync()
        after = self.counts()
        self.assertEqual(report.status, SyncRun.Status.SUCCESS)
        totals = report.totals()
        self.assertEqual((totals["created"], totals["updated"]), (0, 0))
        self.assertGreater(totals["unchanged"], 0)
        before["SyncRun"] += 1
        self.assertEqual(before, after)

    def test_dry_run_writes_nothing(self):
        report = self.sync(dry_run=True)
        self.assertTrue(report.dry_run)
        self.assertIsNone(report.run_id)
        self.assertEqual(report.status, SyncRun.Status.SUCCESS)
        self.assertGreater(report.totals()["created"], 0)
        self.assertTrue(all(v == 0 for v in self.counts().values()), self.counts())
        self.assertIn("aucune écriture", format_report(report))

    def test_dry_run_after_real_sync_changes_nothing(self):
        self.sync()
        before = self.counts()
        self.sources.devices.append(nb_device(6, "nouveau"))
        report = self.sync(dry_run=True)
        self.assertEqual(report.steps[0].created, 1)
        self.assertEqual(before, self.counts())

    def test_partial_failure_keeps_last_valid_data(self):
        self.sync()
        self.sources.netbox_handler = lambda r, p: (503, {"detail": TOKEN})
        report = self.sync()
        self.assertEqual(report.status, SyncRun.Status.PARTIAL)
        netbox_step = report.steps[0]
        self.assertEqual(netbox_step.status, "failed")
        self.assertIn("HTTP 503", netbox_step.error)
        self.assertEqual([s.status for s in report.steps[1:]], ["success"] * 3)
        self.assertEqual(Device.objects.filter(in_netbox=True).count(), 5)
        self.assertEqual(Device.objects.get(netbox_id=1).status, Device.Status.SUCCESS)

        anomaly = SyncAnomaly.objects.get(kind="source_unavailable", is_open=True)
        self.assertEqual(anomaly.stage, "netbox")
        state = SourceState.objects.get(source="netbox")
        self.assertEqual((state.last_status, state.consecutive_failures), ("failed", 1))
        run = SyncRun.objects.first()
        self.assertIn("netbox", run.error_message)
        self.assertNotIn(TOKEN, run.error_message)
        self.assertFalse(database_contains(TOKEN))

        # Retour à la normale : anomalie résolue, compteur remis à zéro.
        self.sources.netbox_handler = None
        self.assertEqual(self.sync().status, SyncRun.Status.SUCCESS)
        anomaly.refresh_from_db()
        self.assertFalse(anomaly.is_open)
        self.assertEqual(SourceState.objects.get(source="netbox").consecutive_failures, 0)

    def test_interrupted_pagination_archives_nothing(self):
        self.sync()

        def handler(request, params):
            if int(params.get("offset", 0)) >= 2:
                raise requests.ConnectionError(f"coupure {TOKEN}")
            return 200, {"count": 5, "results": self.sources.devices[:2],
                         "next": "http://netbox.test.invalid/api/dcim/devices/?limit=2&offset=2"}

        self.sources.netbox_handler = handler
        report = self.sync()
        self.assertEqual(report.steps[0].status, "failed")
        self.assertEqual(Device.objects.filter(in_netbox=True).count(), 5)
        self.assertNotIn(TOKEN, report.steps[0].error)

    def test_all_sources_down(self):
        self.sync()
        self.sources.netbox_handler = lambda r, p: (500, {})
        self.sources.oxidized_handler = lambda r, p: (500, {})
        connectors = self.sources.connectors()
        connectors.git = _Unavailable("Dépôt Git introuvable.")  # Git indisponible
        report = run_sync(connectors)
        self.assertEqual(report.status, SyncRun.Status.FAILED)
        self.assertEqual(Device.objects.filter(in_netbox=True).count(), 5)
        self.assertEqual(OxidizedNode.objects.filter(is_present=True).count(), 3)
        self.assertEqual(Device.objects.get(netbox_id=1).status, Device.Status.SUCCESS)

    def test_unexpected_error_is_sanitized(self):
        def handler(request, params):
            raise ValueError(f"Authorization: Bearer {TOKEN}")

        self.sources.oxidized_handler = handler
        report = self.sync()
        step = report.steps[1]
        self.assertEqual(step.status, "failed")
        self.assertIn("Erreur interne", step.error)
        self.assertNotIn(TOKEN, step.error)
        self.assertFalse(database_contains(TOKEN))

    def test_source_selection(self):
        report = self.sync(sources=["netbox"])
        self.assertEqual([s.source for s in report.steps], ["netbox", "matching"])
        self.assertEqual(GitCommit.objects.count(), 0)
        self.assertEqual(OxidizedNode.objects.count(), 0)

    def test_unconfigured_sources_are_skipped(self):
        report = run_sync(Connectors(errors={"netbox": "NetBox n'est pas configuré."}))
        self.assertEqual([s.status for s in report.steps], ["skipped", "skipped", "skipped", "success"])
        self.assertEqual(report.status, SyncRun.Status.SUCCESS)

    def test_secrets_never_reach_database(self):
        self.sync()
        self.assertFalse(database_contains(CANARY))
        self.assertFalse(database_contains(TOKEN))
        self.assertFalse(database_contains("CONTENU-CONFIG-SECRET-XYZ"))

    def test_stale_running_run_is_marked_interrupted(self):
        from core.timeutils import utcnow
        stale = SyncRun.objects.create(started_at=utcnow(), sources="netbox")
        self.sync()
        stale.refresh_from_db()
        self.assertEqual(stale.status, SyncRun.Status.INTERRUPTED)

    def test_demo_and_real_data_are_never_mixed(self):
        self.sync()
        demo = self.sources.connectors(self.repo.path)
        demo.is_demo = True
        with self.assertRaises(SyncRefused):
            run_sync(demo)

    def test_git_incremental_through_engine(self):
        self.sync()
        self.repo.write("rtr-01", config_lines("rtr-01", extra=3))
        self.repo.commit()
        report = self.sync()
        git_step = report.steps[2]
        self.assertEqual((git_step.analysed, git_step.details["mode"]), (1, "incrémental"))
        self.assertEqual(Device.objects.get(netbox_id=1).version_count, 2)


class ConcurrencyTests(SyncScenarioMixin, TestCase):
    def other_connection(self):
        settings = connection.settings_dict
        return psycopg.connect(
            dbname=settings["NAME"], user=settings["USER"], password=settings["PASSWORD"],
            host=settings["HOST"], port=settings["PORT"], autocommit=True,
        )

    def test_concurrent_execution_is_refused(self):
        with self.other_connection() as other:
            other.execute("SELECT pg_advisory_lock(%s)", [lock_key(LOCK_NAME)])
            with self.assertRaises(SyncAlreadyRunning):
                self.sync()
            other.execute("SELECT pg_advisory_unlock(%s)", [lock_key(LOCK_NAME)])
        self.assertEqual(SyncRun.objects.count(), 0)
        self.assertEqual(self.sync().status, SyncRun.Status.SUCCESS)

    @override_settings(**NO_INTEGRATIONS)
    def test_command_exit_code_when_locked(self):
        with self.other_connection() as other:
            other.execute("SELECT pg_advisory_lock(%s)", [lock_key(LOCK_NAME)])
            with self.assertRaises(CommandError) as ctx:
                call_command("sync_network", stdout=StringIO())
            self.assertEqual(ctx.exception.returncode, 3)
            other.execute("SELECT pg_advisory_unlock(%s)", [lock_key(LOCK_NAME)])

    def test_lock_is_released_after_failure(self):
        self.sources.netbox_handler = lambda r, p: (500, {})
        self.sync()
        with self.other_connection() as other:
            acquired = other.execute("SELECT pg_try_advisory_lock(%s)",
                                     [lock_key(LOCK_NAME)]).fetchone()[0]
            self.assertTrue(acquired)
            other.execute("SELECT pg_advisory_unlock(%s)", [lock_key(LOCK_NAME)])


class CommandTests(TestCase):
    @override_settings(**NO_INTEGRATIONS)
    def test_sync_network_without_integrations(self):
        out = StringIO()
        call_command("sync_network", "--dry-run", stdout=out)
        self.assertIn("Non exécutée", out.getvalue())
        self.assertIn("aucune écriture", out.getvalue())
        self.assertEqual(SyncRun.objects.count(), 0)

    @override_settings(**{**NO_INTEGRATIONS, "NETBOX_URL": "http://127.0.0.1:9", "NETBOX_TOKEN": TOKEN,
                          "NETBOX_TIMEOUT": 1})
    def test_sync_network_reports_partial_failure(self):
        out = StringIO()
        with self.assertRaises(CommandError) as ctx:
            call_command("sync_network", "--source", "netbox", stdout=out)
        self.assertEqual(ctx.exception.returncode, 1)
        self.assertNotIn(TOKEN, out.getvalue())
        self.assertEqual(SyncRun.objects.get().status, SyncRun.Status.FAILED)

    @override_settings(DEMO_MODE=True, APP_ENV="production")
    def test_sync_network_refuses_demo_in_production(self):
        with self.assertRaises(CommandError):
            call_command("sync_network", stdout=StringIO())

    @override_settings(**{**NO_INTEGRATIONS, "SYNC_ENABLED": False})
    def test_scheduler_disabled_contacts_nothing(self):
        call_command("sync_scheduler", "--once")
        self.assertEqual(SyncRun.objects.count(), 0)

    @override_settings(**{**NO_INTEGRATIONS, "SYNC_ENABLED": True})
    def test_scheduler_runs_once(self):
        call_command("sync_scheduler", "--once")
        self.assertEqual(SyncRun.objects.get().trigger, SyncRun.Trigger.SCHEDULED)


class TransactionalDryRunTests(SyncScenarioMixin, TransactionTestCase):
    """Dry-run vérifié hors transaction de test (véritable annulation)."""

    def test_dry_run_commits_nothing(self):
        self.sync(dry_run=True)
        self.assertTrue(all(v == 0 for v in self.counts().values()), self.counts())
