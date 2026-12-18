from datetime import datetime, timedelta, timezone

from django.test import TestCase

from core.timeutils import utcnow
from integrations.models import CollectionResult, OxidizedNode, SyncAnomaly
from integrations.services.common import IncompleteData, SourceUnavailable
from integrations.services.oxidized import classify_status, import_oxidized, parse_node

from .helpers import CANARY, OX_HOST, T0, FakeSources, collector, database_contains, ox_node


class OxidizedImportTests(TestCase):
    def setUp(self):
        self.sources = FakeSources(nodes=[
            ox_node("rtr-01", "192.0.2.1"),
            ox_node("rtr-02", "192.0.2.2", status="no_connection", duration=30),
        ])

    def run_import(self):
        anomalies = collector("oxidized")
        stats = import_oxidized(self.sources.oxidized(), anomalies, utcnow())
        anomalies.persist()
        return stats

    def test_nodes_and_results_are_imported(self):
        stats = self.run_import()
        self.assertEqual((stats.analysed, stats.created), (2, 2))
        ok = OxidizedNode.objects.get(name="rtr-01")
        self.assertEqual(ok.ip, "192.0.2.1")
        self.assertEqual(ok.model, "ios")
        self.assertEqual(ok.collection_status, "success")
        self.assertEqual(ok.last_attempt_at, T0)
        self.assertEqual(ok.last_success_at, T0 + timedelta(seconds=5))
        self.assertAlmostEqual(ok.last_duration, 5.5)
        failed = OxidizedNode.objects.get(name="rtr-02")
        self.assertEqual(failed.collection_status, "failure")
        self.assertEqual(failed.last_attempt_status, "no_connection")
        self.assertIsNone(failed.last_success_at)
        self.assertEqual(CollectionResult.objects.count(), 2)
        self.assertEqual(self.sources.transport.calls[0]["url"], f"http://{OX_HOST}/nodes.json")

    def test_vars_are_never_stored(self):
        self.run_import()
        self.assertFalse(database_contains(CANARY))

    def test_vars_are_dropped_by_the_client(self):
        nodes = self.sources.oxidized().fetch_nodes()
        self.assertTrue(all("vars" not in node for node in nodes))
        self.assertNotIn(CANARY, repr(nodes))

    def test_dates_are_utc(self):
        self.run_import()
        node = OxidizedNode.objects.get(name="rtr-01")
        self.assertEqual(node.last_attempt_at.utcoffset(), timedelta(0))
        self.assertEqual(node.last_attempt_at, datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc))

    def test_same_observation_twice_creates_no_duplicate(self):
        self.run_import()
        stats = self.run_import()
        self.assertEqual((stats.created, stats.updated, stats.unchanged), (0, 0, 2))
        self.assertEqual(CollectionResult.objects.count(), 2)
        self.assertEqual(stats.details["nouvelles_collectes"], 0)

    def test_failure_after_success_keeps_last_success(self):
        self.run_import()
        later = T0 + timedelta(minutes=10)
        self.sources.nodes[0] = ox_node("rtr-01", "192.0.2.1", status="no_connection", start=later)
        self.run_import()
        node = OxidizedNode.objects.get(name="rtr-01")
        self.assertEqual(node.collection_status, "failure")
        self.assertEqual(node.last_attempt_at, later)
        self.assertEqual(node.last_success_at, T0 + timedelta(seconds=5))
        self.assertEqual(node.collection_results.count(), 2)

        # Nouvelle réussite : la dernière réussite avance.
        success = T0 + timedelta(minutes=20)
        self.sources.nodes[0] = ox_node("rtr-01", "192.0.2.1", start=success, duration=4)
        self.run_import()
        node.refresh_from_db()
        self.assertEqual(node.collection_status, "success")
        self.assertEqual(node.last_success_at, success + timedelta(seconds=4))

    def test_older_attempt_does_not_replace_current_state(self):
        self.run_import()
        self.sources.nodes[0] = ox_node("rtr-01", "192.0.2.1", status="no_connection",
                                        start=T0 - timedelta(hours=1))
        self.run_import()
        node = OxidizedNode.objects.get(name="rtr-01")
        self.assertEqual(node.collection_status, "success")
        self.assertEqual(node.last_attempt_at, T0)

    def test_unknown_status_is_flagged(self):
        self.sources.nodes = [ox_node("rtr-03", "192.0.2.3", status="statut_futur")]
        self.run_import()
        node = OxidizedNode.objects.get(name="rtr-03")
        self.assertEqual(node.collection_status, "unknown")
        self.assertTrue(SyncAnomaly.objects.filter(kind=SyncAnomaly.Kind.UNKNOWN_STATUS).exists())

    def test_never_collected_node_is_pending(self):
        self.sources.nodes = [{"name": "nouveau", "ip": "192.0.2.9", "last": None,
                               "status": "never", "time": "never", "mtime": "unknown"}]
        self.run_import()
        node = OxidizedNode.objects.get(name="nouveau")
        self.assertEqual(node.collection_status, "pending")
        self.assertFalse(CollectionResult.objects.exists())

    def test_invalid_ip_and_missing_name(self):
        self.sources.nodes = [{"name": "hote", "ip": "hote.exemple.invalid", "last": {}},
                              {"ip": "192.0.2.1"}, "pas-un-objet"]
        stats = self.run_import()
        self.assertEqual(stats.analysed, 2)
        self.assertIsNone(OxidizedNode.objects.get(name="hote").ip)
        self.assertEqual(SyncAnomaly.objects.filter(kind=SyncAnomaly.Kind.INCOMPLETE_DATA).count(), 2)

    def test_absent_node_is_marked_not_deleted(self):
        self.sources.nodes += [ox_node(f"sw-{i}", f"192.0.2.{20 + i}") for i in range(8)]
        self.run_import()
        self.sources.nodes = self.sources.nodes[1:]
        self.run_import()
        node = OxidizedNode.objects.get(name="rtr-01")
        self.assertFalse(node.is_present)
        self.assertIsNotNone(node.missing_since)
        self.assertEqual(node.collection_results.count(), 1)

    def test_empty_response_never_marks_nodes_absent(self):
        self.run_import()
        self.sources.nodes = []
        self.run_import()
        self.assertEqual(OxidizedNode.objects.filter(is_present=True).count(), 2)

    def test_invalid_responses(self):
        self.sources.oxidized_handler = lambda r, p: (200, {"nodes": []})
        with self.assertRaises(IncompleteData):
            self.sources.oxidized().fetch_nodes()
        self.sources.oxidized_handler = lambda r, p: (502, {})
        with self.assertRaises(SourceUnavailable):
            self.sources.oxidized().fetch_nodes()


class OxidizedParsingTests(TestCase):
    def test_classify_status(self):
        self.assertEqual(classify_status("success"), "success")
        self.assertEqual(classify_status("no_connection"), "failure")
        self.assertEqual(classify_status("TIMEOUT"), "failure")
        self.assertIsNone(classify_status("never"))
        self.assertIsNone(classify_status(None))
        self.assertEqual(classify_status("inattendu"), "unknown")

    def test_parse_node_with_group_and_fallbacks(self):
        data = parse_node({"name": "rtr", "group": "nord", "ip": "2001:db8::1",
                           "last": {"start": "2026-12-18 12:58:34 UTC",
                                    "end": "2026-12-18 12:58:41 UTC", "status": "success",
                                    "time": "invalide"}})
        self.assertEqual(data["full_name"], "nord/rtr")
        self.assertEqual(data["ip"], "2001:db8::1")
        self.assertEqual(data["duration"], 7.0)
        self.assertEqual(data["attempt_at"], datetime(2026, 12, 18, 12, 58, 34, tzinfo=timezone.utc))
