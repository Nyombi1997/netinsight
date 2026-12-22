import ipaddress
import os
import shutil
import tempfile
from collections import Counter
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from core.timeutils import utcnow
from devices.models import Device
from integrations.demo.dataset import TOTAL_COMMITS, VARS_CANARY, build_dataset
from integrations.models import SyncRun
from integrations.services.summary import database_summary

from .helpers import database_contains

DOC_NETWORKS = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]


def demo_settings(path, **extra):
    values = dict(APP_ENV="development", DEMO_MODE=True, NETBOX_URL="", NETBOX_TOKEN="",
                  OXIDIZED_URL="", OXIDIZED_GIT_PATH="", DEMO_GIT_PATH=path)
    values.update(extra)
    return override_settings(**values)


class DemoDatasetTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dataset = build_dataset()

    def test_volumes_match_the_scenarios(self):
        d = self.dataset
        self.assertEqual(len(d.devices), 227)
        self.assertEqual(len(d.sites), 73)
        self.assertEqual(sum(1 for x in d.devices if x["primary_ip"]), 39)
        names = Counter(x["name"] for x in d.devices)
        self.assertEqual([n for n, c in names.items() if c > 1], [d.scenario["duplicate_name"]])
        self.assertEqual(len(d.nodes), 39)
        statuses = Counter(n["last"]["status"] for n in d.nodes)
        self.assertEqual(statuses, {"success": 37, "no_connection": 2})
        self.assertEqual(len(d.commits), TOTAL_COMMITS)
        self.assertEqual(len(d.scenario["final_files"]), 39)
        self.assertEqual(len(d.scenario["renames"]), 3)
        self.assertGreater(len(d.commits[0].operations), 1)
        self.assertTrue(any(len(c.operations) > 1 for c in d.commits[1:]))

    def test_dataset_is_reproducible(self):
        again = build_dataset()
        self.assertEqual(again.devices, self.dataset.devices)
        self.assertEqual(again.nodes, self.dataset.nodes)
        self.assertEqual([(c.timestamp, c.operations) for c in again.commits],
                         [(c.timestamp, c.operations) for c in self.dataset.commits])

    def test_only_documentation_addresses(self):
        addresses = [x["primary_ip"]["address"].split("/")[0] for x in self.dataset.devices if x["primary_ip"]]
        addresses += [n["ip"] for n in self.dataset.nodes]
        for address in addresses:
            ip = ipaddress.ip_address(address)
            self.assertTrue(any(ip in net for net in DOC_NETWORKS), address)

    def test_changes_are_spread_over_recent_months(self):
        stamps = [c.timestamp for c in self.dataset.commits]
        self.assertEqual(stamps, sorted(stamps))
        span_days = (stamps[-1] - stamps[0]) / 86400
        self.assertGreater(span_days, 150)


class SeedDemoTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cp-demo-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, "demo", "configs.git")

    def seed(self, *args):
        out = StringIO()
        call_command("seed_demo", *args, stdout=out)
        return out.getvalue()

    def test_fixed_anchor_is_reused_and_change_refused(self):
        from integrations.demo.gitbuilder import head_of
        with demo_settings(self.path):
            self.seed("--anchor-date", "2026-12-15", "--no-sync")
            before = head_of(self.path)
            self.assertTrue(before)
            self.assertIn("inchangé", self.seed("--no-sync"))
            with self.assertRaisesMessage(CommandError, "diffère"):
                self.seed("--anchor-date", "2027-01-01", "--no-sync")
            self.assertEqual(head_of(self.path), before)

    def test_refused_in_production(self):
        with demo_settings(self.path, APP_ENV="production"):
            with self.assertRaisesMessage(CommandError, "production"):
                self.seed()
        self.assertFalse(os.path.exists(self.path))

    def test_refused_without_demo_mode(self):
        with demo_settings(self.path, DEMO_MODE=False):
            with self.assertRaisesMessage(CommandError, "DEMO_MODE"):
                self.seed()

    def test_refused_when_real_integrations_are_configured(self):
        with demo_settings(self.path, NETBOX_URL="http://netbox.invalid"):
            with self.assertRaisesMessage(CommandError, "NETBOX_URL"):
                self.seed()

    def test_refused_when_database_holds_real_data(self):
        SyncRun.objects.create(started_at=utcnow(), sources="netbox", is_demo=False)
        with demo_settings(self.path):
            with self.assertRaisesMessage(CommandError, "réelles"):
                self.seed()

    def test_refuses_to_overwrite_a_foreign_repository(self):
        os.makedirs(self.path)
        with demo_settings(self.path):
            with self.assertRaisesMessage(CommandError, "pas un dépôt de démonstration"):
                self.seed("--no-sync")

    def test_seed_imports_expected_volumes_and_is_idempotent(self):
        with demo_settings(self.path):
            output = self.seed()
            self.assertIn("créé", output)
            summary = database_summary()
            expected = {
                "equipements_netbox": 227, "equipements_avec_ip_principale": 39,
                "equipements_sans_ip_principale": 188, "noms_en_doublon": 1, "sites": 73,
                "regions": 6, "constructeurs": 4, "modeles": 8, "noeuds_oxidized": 39,
                "collectes_succes": 37, "collectes_echec": 2, "fichiers_git_presents": 39,
                "fichiers_rattaches": 37, "historiques_orphelins": 2, "noeuds_sans_fichier": 2,
                "commits": 290,
            }
            for key, value in expected.items():
                self.assertEqual(summary[key], value, key)
            self.assertEqual(summary["correspondances"],
                             {"auto": 35, "controlled": 1, "warning": 1, "to_verify": 1,
                              "unreferenced": 1, }, summary["correspondances"])
            statuses = summary["statuts_equipements"]
            self.assertEqual(statuses["failure"], 2)
            self.assertEqual(statuses["unreferenced"], 1)
            self.assertFalse(database_contains(VARS_CANARY))
            self.assertFalse(database_contains("DEMO-NOT-A-SECRET"))

            renamed = Device.objects.get(name=build_dataset().scenario["renames"][0][1])
            self.assertEqual(renamed.version_count,
                             sum(f.version_count for f in renamed.source_matches.get().node
                                 .config_files.get().lineage()))
            self.assertGreater(renamed.version_count, 1)

            runs_before = SyncRun.objects.count()
            output = self.seed()
            self.assertIn("inchangé", output)
            run = SyncRun.objects.first()
            self.assertEqual(SyncRun.objects.count(), runs_before + 1)
            self.assertEqual((run.created, run.updated), (0, 0), output)
            self.assertEqual(database_summary(), summary)

            # Seconde synchronisation par la commande standard.
            out = StringIO()
            call_command("sync_network", stdout=out)
            self.assertIn("[démonstration]", out.getvalue())
            last = SyncRun.objects.first()
            self.assertEqual((last.created, last.updated), (0, 0))
