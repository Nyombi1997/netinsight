from django.db import IntegrityError, transaction
from django.test import TestCase

from configurations.models import ConfigFile
from core.timeutils import utcnow
from devices.models import Device
from integrations.models import OxidizedNode, Source, SourceMatch, SourceState, SyncAnomaly
from integrations.services import consolidation, matching
from integrations.services.common import AnomalyCollector, StepStats, normalize_name


def device(netbox_id, name, ip=None, **extra):
    return Device.objects.create(
        netbox_id=netbox_id, name=name, normalized_name=normalize_name(name),
        primary_ip=ip, in_netbox=True, **extra,
    )


def node(name, ip=None, status="success", **extra):
    now = utcnow()
    return OxidizedNode.objects.create(
        full_name=extra.pop("full_name", name), name=name, normalized_name=normalize_name(name),
        ip=ip, collection_status=status, first_seen_at=now, last_seen_at=now, **extra,
    )


class MatchingTests(TestCase):
    def reconcile(self):
        anomalies = AnomalyCollector(Source.MATCHING)
        stats = StepStats()
        matching.reconcile_devices(anomalies, utcnow(), stats)
        matching.reconcile_files(anomalies, stats)
        consolidation.refresh_file_aggregates()
        consolidation.consolidate_devices(utcnow())
        anomalies.persist()
        return stats

    def match(self, name):
        return SourceMatch.objects.get(node__name=name)

    def anomaly_kinds(self):
        return set(SyncAnomaly.objects.filter(is_open=True).values_list("kind", flat=True))

    def test_exact_unique_name_is_linked_automatically(self):
        d = device(1, "rtr-01", "192.0.2.1")
        node("rtr-01", "192.0.2.99")  # IP de collecte distincte, inconnue de NetBox
        self.reconcile()
        m = self.match("rtr-01")
        self.assertEqual((m.device, m.method, m.status), (d, "exact_name", "auto"))
        d.refresh_from_db()
        self.assertEqual(d.status, Device.Status.SUCCESS)
        self.assertEqual(d.identification_status, Device.Identification.MATCHED)
        self.assertEqual(d.collection_ip, "192.0.2.99")
        self.assertTrue(d.in_oxidized)

    def test_normalized_name_is_controlled(self):
        d = device(1, "rtr-01")
        node("RTR_01")
        self.reconcile()
        m = self.match("RTR_01")
        self.assertEqual((m.device, m.status), (d, "controlled"))
        self.assertIn(SyncAnomaly.Kind.NORMALIZED_MATCH, self.anomaly_kinds())

    def test_duplicate_name_resolved_by_single_ip(self):
        d1 = device(1, "sw-dup", "192.0.2.1")
        d2 = device(2, "sw-dup")
        node("sw-dup", "192.0.2.1")
        self.reconcile()
        m = self.match("sw-dup")
        self.assertEqual((m.device, m.method, m.status), (d1, "name_ip", "warning"))
        self.assertIn(SyncAnomaly.Kind.NAME_IP_MATCH, self.anomaly_kinds())
        d1.refresh_from_db()
        d2.refresh_from_db()
        self.assertEqual(d1.status, Device.Status.TO_VERIFY)
        self.assertEqual(d2.status, Device.Status.UNMONITORED)

    def test_duplicate_name_without_ip_is_ambiguous(self):
        d1, d2 = device(1, "sw-dup"), device(2, "sw-dup")
        node("sw-dup", "192.0.2.50")
        self.reconcile()
        m = self.match("sw-dup")
        self.assertIsNone(m.device)
        self.assertEqual(m.status, "ambiguous")
        self.assertEqual(set(m.candidates.all()), {d1, d2})
        for d in (d1, d2):
            d.refresh_from_db()
            self.assertEqual(d.status, Device.Status.TO_VERIFY)
            self.assertFalse(d.in_oxidized)
        self.assertFalse(Device.objects.filter(netbox_id__isnull=True).exists())

    def test_same_ip_different_name_requires_manual_validation(self):
        d = device(1, "rtr-01", "192.0.2.1")
        node("ancien-nom", "192.0.2.1")
        self.reconcile()
        m = self.match("ancien-nom")
        self.assertIsNone(m.device)
        self.assertEqual((m.method, m.status), ("ip_only", "to_verify"))
        self.assertEqual(list(m.candidates.all()), [d])
        self.assertIn(SyncAnomaly.Kind.IP_ONLY_MATCH, self.anomaly_kinds())

    def test_name_ip_conflict_is_never_merged(self):
        device(1, "rtr-01", "192.0.2.1")
        device(2, "rtr-02", "192.0.2.2")
        node("rtr-01", "192.0.2.2")
        self.reconcile()
        m = self.match("rtr-01")
        self.assertIsNone(m.device)
        self.assertEqual(m.status, "conflict")
        self.assertEqual(m.candidates.count(), 2)
        self.assertIn(SyncAnomaly.Kind.NAME_IP_CONFLICT, self.anomaly_kinds())

    def test_unreferenced_node_creates_single_separate_device(self):
        node("lab-01", "203.0.113.5")
        self.reconcile()
        self.reconcile()
        synthetic = Device.objects.get(source_key="oxidized:lab-01")
        self.assertIsNone(synthetic.netbox_id)
        self.assertEqual(synthetic.status, Device.Status.UNREFERENCED)
        self.assertEqual(Device.objects.count(), 1)

        # L'équipement apparaît dans NetBox : association, l'ancien est archivé.
        d = device(5, "lab-01")
        self.reconcile()
        self.assertEqual(self.match("lab-01").device, d)
        synthetic.refresh_from_db()
        self.assertEqual(synthetic.status, Device.Status.ARCHIVED)

    def test_two_sources_cannot_share_one_device(self):
        d = device(1, "rtr-01", "192.0.2.1")
        node("rtr-01", "192.0.2.1")
        self.reconcile()
        node("RTR-01", "192.0.2.1", full_name="autre/RTR-01")
        self.reconcile()
        self.assertEqual(self.match("rtr-01").device, d)
        other = self.match("RTR-01")
        self.assertIsNone(other.device)
        self.assertEqual(other.status, "conflict")
        self.assertEqual(SourceMatch.objects.filter(device=d, is_active=True).count(), 1)

    def test_database_forbids_two_active_matches_on_one_device(self):
        d = device(1, "rtr-01")
        a, b = node("a"), node("b")
        SourceMatch.objects.create(node=a, device=d, status="auto")
        with self.assertRaises(IntegrityError), transaction.atomic():
            SourceMatch.objects.create(node=b, device=d, status="auto")

    def test_netbox_rename_keeps_link(self):
        d = device(1, "rtr-01", "192.0.2.1")
        node("rtr-01", "192.0.2.1")
        self.reconcile()
        d.name, d.normalized_name = "rtr-01-renomme", "rtr-01-renomme"
        d.save()
        self.reconcile()
        m = self.match("rtr-01")
        self.assertEqual((m.device, m.method, m.status), (d, "previous", "warning"))
        self.assertIn(SyncAnomaly.Kind.RENAMED_DEVICE, self.anomaly_kinds())
        d.refresh_from_db()
        self.assertEqual(d.identification_status, Device.Identification.RENAMED)

    def test_manual_decision_is_preserved(self):
        d = device(1, "rtr-01")
        n = node("x-inconnu")
        SourceMatch.objects.create(node=n, device=d, method="manual", status="manual", is_manual=True)
        self.reconcile()
        m = self.match("x-inconnu")
        self.assertEqual((m.device, m.status, m.is_manual), (d, "manual", True))

    def test_device_absent_from_oxidized_is_not_a_failure(self):
        d = device(1, "rtr-01")
        self.reconcile()
        d.refresh_from_db()
        self.assertEqual(d.status, Device.Status.UNMONITORED)
        self.assertEqual(d.collection_status, Device.CollectionStatus.NONE)

    def test_failed_collection_and_archived_device(self):
        d = device(1, "rtr-01")
        node("rtr-01", status="failure")
        archived = device(2, "rtr-02")
        archived.in_netbox = False
        archived.save()
        self.reconcile()
        d.refresh_from_db()
        archived.refresh_from_db()
        self.assertEqual(d.status, Device.Status.FAILURE)
        self.assertEqual(archived.status, Device.Status.ARCHIVED)

    def test_removed_node_keeps_history_on_device(self):
        d = device(1, "rtr-01")
        n = node("rtr-01")
        ConfigFile.objects.create(path="rtr-01", version_count=0)
        self.reconcile()
        n.is_present = False
        n.save()
        self.reconcile()
        m = self.match("rtr-01")
        self.assertEqual(m.device, d)
        self.assertFalse(m.is_active)
        d.refresh_from_db()
        self.assertEqual(d.status, Device.Status.UNMONITORED)

    def test_files_orphans_and_missing_configurations(self):
        SourceState.objects.create(source=Source.GIT, last_success_at=utcnow())
        device(1, "rtr-01")
        device(2, "rtr-02")
        node("rtr-01")
        node("rtr-02", status="failure")
        ConfigFile.objects.create(path="rtr-01")
        ConfigFile.objects.create(path="ancien-equipement")
        self.reconcile()
        self.assertEqual(ConfigFile.objects.get(path="rtr-01").node.name, "rtr-01")
        self.assertIsNone(ConfigFile.objects.get(path="ancien-equipement").node)
        kinds = self.anomaly_kinds()
        self.assertIn(SyncAnomaly.Kind.ORPHAN_HISTORY, kinds)
        self.assertIn(SyncAnomaly.Kind.MISSING_CONFIG, kinds)
        missing = SyncAnomaly.objects.get(kind=SyncAnomaly.Kind.MISSING_CONFIG)
        self.assertEqual(missing.node.name, "rtr-02")
        self.assertTrue(Device.objects.get(netbox_id=1).in_git)

    def test_ambiguous_git_file_is_not_attached(self):
        node("rtr-01", full_name="nord/rtr-01", group="nord")
        node("rtr-01", full_name="sud/rtr-01", group="sud")
        ConfigFile.objects.create(path="rtr-01")
        ConfigFile.objects.create(path="nord/rtr-01")
        self.reconcile()
        self.assertIsNone(ConfigFile.objects.get(path="rtr-01").node)
        self.assertEqual(ConfigFile.objects.get(path="nord/rtr-01").node.full_name, "nord/rtr-01")
        self.assertIn(SyncAnomaly.Kind.AMBIGUOUS_FILE, self.anomaly_kinds())

    def test_reconcile_is_idempotent(self):
        device(1, "rtr-01", "192.0.2.1")
        node("rtr-01", "192.0.2.1")
        node("lab", "203.0.113.1")
        self.reconcile()
        stats = self.reconcile()
        self.assertEqual(stats.created, 0)
        self.assertEqual(stats.updated, 0)

    def test_resolved_anomalies_are_closed(self):
        device(1, "rtr-01")
        node("RTR-01")
        self.reconcile()
        self.assertIn(SyncAnomaly.Kind.NORMALIZED_MATCH, self.anomaly_kinds())
        OxidizedNode.objects.filter(name="RTR-01").update(name="rtr-01", normalized_name="rtr-01")
        self.reconcile()
        self.assertNotIn(SyncAnomaly.Kind.NORMALIZED_MATCH, self.anomaly_kinds())
        self.assertIsNotNone(SyncAnomaly.objects.get(kind=SyncAnomaly.Kind.NORMALIZED_MATCH).resolved_at)
