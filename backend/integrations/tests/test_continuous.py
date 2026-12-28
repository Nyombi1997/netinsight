from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from capacities.models import Scan
from integrations.management.commands.sync_scheduler import Schedule, intervals
from integrations.models import OxidizedNode
from .test_sync import SyncScenarioMixin


class ClockTests(SimpleTestCase):
    @override_settings(NETBOX_SYNC_INTERVAL_SECONDS=600, OXIDIZED_SYNC_INTERVAL_SECONDS=120,
                       GIT_SYNC_INTERVAL_SECONDS=120)
    def test_ten_minutes(self):
        plan = Schedule(intervals())
        calls = []
        for t in range(601):
            plan.tick(t, lambda sources: calls.append((t, list(sources))) or True)
        all_sources = ["netbox", "oxidized", "git"]
        self.assertEqual(calls, [(0, all_sources), *[(n, ["oxidized","git"]) for n in (120,240,360,480)],
                                 (600, all_sources)])

    def test_independent_and_lock_retry(self):
        schedule = Schedule({"a": 60,"b": 75})
        self.assertEqual(schedule.tick(0, lambda _: False), 10)
        self.assertEqual(schedule.tick(10, lambda _: True), 70)
        self.assertEqual(schedule.tick(70, lambda s: s == ["a"]), 85)
        self.assertEqual(schedule.tick(85, lambda s: s == ["b"]), 130)

    def test_legacy(self):
        from config.settings import _sync_seconds
        with patch.dict("os.environ", {"SYNC_INTERVAL_MINUTES":"7","GIT_SYNC_INTERVAL_SECONDS":""}):
            with override_settings(SYNC_INTERVAL_MINUTES=7):
                with patch("config.settings.SYNC_INTERVAL_MINUTES",7):
                    self.assertEqual(_sync_seconds("GIT",120),420)


class ContinuousTests(SyncScenarioMixin, TestCase):
    @override_settings(DEMO_MODE=False, CONFIG_READER_MODE="disabled")
    def test_worker_uses_masked_mount(self):
        with override_settings(OXIDIZED_GIT_PATH=self.repo.path), patch("audit.discovery.analyse", return_value={"errors":0}) as discover:
            self.sync()
            n = Scan.objects.count()
            self.assertGreater(n,0)
            self.repo.write("rtr-01", ["interface Gi0", " bandwidth 1024"])
            self.repo.commit()
            self.sync(sources=["git"])
            self.assertEqual(Scan.objects.count(),n+1)
            self.sync(sources=["oxidized"])
            self.assertEqual(discover.call_count,2)

    @override_settings(SYNC_MAX_REMOVAL_RATIO=1)
    def test_incomplete_nodes_keep_absent(self):
        self.sync()
        connectors = self.sources.connectors(self.repo.path)
        with patch.object(connectors.oxidized, "fetch_nodes", return_value=[{"name":"rtr-01"},{}]):
            self.sync_with(connectors)
        self.assertEqual(OxidizedNode.objects.filter(is_present=True).count(),3)

    def sync_with(self, connectors):
        from integrations.services.sync import run_sync
        run_sync(connectors,sources=["oxidized"])
