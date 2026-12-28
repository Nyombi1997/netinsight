from unittest import mock

import requests
from django.test import TestCase, override_settings

from devices.models import Device, DeviceType, Manufacturer, Region, Site
from integrations.models import SyncAnomaly
from integrations.services.common import IncompleteData, IntegrationError, SourceUnavailable
from integrations.services.netbox import NetBoxClient, import_netbox

from .helpers import NB_HOST, TOKEN, FakeSources, collector, nb_device


class NetBoxImportTests(TestCase):
    def setUp(self):
        self.sources = FakeSources(
            devices=[nb_device(i, f"rtr-{i:02d}", ip=f"192.0.2.{i}" if i <= 2 else None,
                               site_id=1 + i % 2) for i in range(1, 6)],
        )

    def run_import(self):
        anomalies = collector()
        stats = import_netbox(self.sources.netbox(), anomalies, self.now())
        anomalies.persist()
        return stats, anomalies

    def now(self):
        from core.timeutils import utcnow
        return utcnow()

    def test_paginated_import_reads_every_page(self):
        stats, _ = self.run_import()
        self.assertEqual(stats.analysed, 5)
        self.assertEqual(stats.created, 5)
        self.assertEqual(Device.objects.count(), 5)
        device_calls = [c for c in self.sources.transport.calls if "/devices/" in c["url"]]
        self.assertEqual(len(device_calls), 3)  # 5 objets, pages de 2
        self.assertTrue(all("exclude=config_context" in c["url"] for c in device_calls))

    def test_metadata_is_stored(self):
        self.run_import()
        device = Device.objects.select_related("site__region", "device_type__manufacturer").get(netbox_id=1)
        self.assertEqual(device.name, "rtr-01")
        self.assertEqual(device.primary_ip, "192.0.2.1")
        self.assertEqual(device.site.name, "SITE-02")
        self.assertEqual(device.site.region.name, "Région 2")
        self.assertEqual(device.device_type.model, "MODEL-1")
        self.assertEqual(device.device_type.manufacturer.name, "Constructeur 1")
        self.assertEqual((device.role, device.platform, device.serial), ("Routeur", "DemoOS", "SN1"))
        self.assertEqual(device.netbox_status, "active")
        self.assertEqual(device.netbox_last_updated.utcoffset().total_seconds(), 0)
        self.assertTrue(device.in_netbox)
        self.assertEqual(Region.objects.count(), 2)
        self.assertEqual(Site.objects.count(), 2)

    def test_bearer_token_is_sent_only_to_configured_host(self):
        self.run_import()
        for call in self.sources.transport.calls:
            self.assertIn(f"//{NB_HOST}/", call["url"])
            self.assertEqual(call["headers"]["Authorization"], f"Bearer {TOKEN}")
            self.assertIsNotNone(call["timeout"])

    def test_foreign_next_link_is_rebuilt_on_configured_origin(self):
        devices = self.sources.devices

        def handler(request, params):
            offset = int(params.get("offset", 0))
            nxt = "http://attaquant.invalid/api/dcim/devices/?limit=2&offset=2" if offset == 0 else None
            return 200, {"count": 4 if offset == 0 else 4, "next": nxt,
                         "results": devices[offset:offset + 2]}

        self.sources.devices = devices[:4]
        self.sources.netbox_handler = handler
        client = self.sources.netbox()
        results, expected, _ = client.fetch_devices()
        self.assertEqual(len(results), 4)
        self.assertEqual(client.foreign_next_links, 1)
        hosts = {c["url"].split("/")[2] for c in self.sources.transport.calls}
        self.assertEqual(hosts, {NB_HOST})

    def test_next_link_outside_api_is_refused(self):
        self.sources.netbox_handler = lambda r, p: (
            200, {"count": 3, "next": "http://netbox.test.invalid/admin/?x=1", "results": []})
        with self.assertRaises(IncompleteData):
            self.sources.netbox().fetch_devices()

    def test_missing_and_null_fields_do_not_break_import(self):
        self.sources.devices = [
            {"id": 10, "name": None, "device_type": None, "role": None, "platform": None,
             "serial": None, "site": None, "primary_ip": None, "status": None, "last_updated": None},
            {"id": 11, "name": "sw-11", "status": "offline", "device_role": {"name": "Commutateur"},
             "primary_ip4": {"address": "198.51.100.11/24"}, "last_updated": "date invalide"},
            {"name": "sans-identifiant"},
            "pas-un-objet",
        ]
        stats, anomalies = self.run_import()
        self.assertEqual(Device.objects.count(), 2)
        unnamed = Device.objects.get(netbox_id=10)
        self.assertEqual(unnamed.name, "")
        self.assertIsNone(unnamed.site)
        self.assertIsNone(unnamed.device_type)
        self.assertIsNone(unnamed.primary_ip)
        self.assertIn("NetBox #10", str(unnamed))
        other = Device.objects.get(netbox_id=11)
        self.assertEqual(other.role, "Commutateur")
        self.assertEqual(other.netbox_status, "offline")
        self.assertEqual(other.primary_ip, "198.51.100.11")
        self.assertIsNone(other.netbox_last_updated)
        kinds = set(SyncAnomaly.objects.values_list("kind", flat=True))
        self.assertIn(SyncAnomaly.Kind.INCOMPLETE_DATA, kinds)

    @override_settings(SYNC_MAX_REMOVAL_RATIO=1)
    def test_invalid_row_prevents_archive_but_keeps_valid_updates(self):
        self.run_import()
        self.sources.devices[-1] = "invalid"
        self.sources.devices[0]["name"] = "nouveau-nom"
        stats, _ = self.run_import()
        self.assertFalse(stats.details["reponse_complete"])
        self.assertEqual(Device.objects.filter(in_netbox=True).count(),5)
        self.assertEqual(Device.objects.get(netbox_id=1).name,"nouveau-nom")

    def test_second_import_reports_unchanged(self):
        self.run_import()
        stats, _ = self.run_import()
        self.assertEqual((stats.created, stats.updated, stats.unchanged), (0, 0, 5))
        self.assertEqual(Device.objects.count(), 5)
        self.assertEqual(Manufacturer.objects.count(), 1)
        self.assertEqual(DeviceType.objects.count(), 1)

    def test_renamed_device_keeps_netbox_identity(self):
        self.run_import()
        original = Device.objects.get(netbox_id=3)
        self.sources.devices[2]["name"] = "rtr-03-nouveau"
        stats, _ = self.run_import()
        self.assertEqual(stats.updated, 1)
        renamed = Device.objects.get(netbox_id=3)
        self.assertEqual(renamed.pk, original.pk)
        self.assertEqual(renamed.name, "rtr-03-nouveau")
        self.assertEqual(Device.objects.count(), 5)

    def test_absent_device_is_archived_not_deleted(self):
        self.run_import()
        self.sources.devices = self.sources.devices[:4]
        stats, _ = self.run_import()
        self.assertEqual(Device.objects.count(), 5)
        archived = Device.objects.get(netbox_id=5)
        self.assertFalse(archived.in_netbox)
        self.assertIsNotNone(archived.archived_at)
        self.assertEqual(stats.details["archives"], 1)

        # Retour dans NetBox : l'archivage est levé.
        self.sources.devices.append(nb_device(5, "rtr-05"))
        self.run_import()
        self.assertTrue(Device.objects.get(netbox_id=5).in_netbox)

    @override_settings(SYNC_MAX_REMOVAL_RATIO=0.2)
    def test_mass_disappearance_is_blocked(self):
        self.run_import()
        self.sources.devices = self.sources.devices[:2]
        self.run_import()
        self.assertEqual(Device.objects.filter(in_netbox=True).count(), 5)
        self.assertTrue(SyncAnomaly.objects.filter(kind=SyncAnomaly.Kind.MASS_REMOVAL_BLOCKED,
                                                   is_open=True).exists())

    def test_empty_response_never_archives(self):
        self.run_import()
        self.sources.devices = []
        self.run_import()
        self.assertEqual(Device.objects.filter(in_netbox=True).count(), 5)

    def test_count_mismatch_prevents_archiving(self):
        self.run_import()
        remaining = self.sources.devices[:4]
        self.sources.netbox_handler = lambda r, p: (200, {"count": 5, "next": None, "results": remaining})
        stats, _ = self.run_import()
        self.assertFalse(stats.details["reponse_complete"])
        self.assertTrue(Device.objects.get(netbox_id=5).in_netbox)

    def test_duplicate_name_is_reported(self):
        self.sources.devices.append(nb_device(6, "rtr-01", site_id=2))
        self.run_import()
        anomaly = SyncAnomaly.objects.get(kind=SyncAnomaly.Kind.DUPLICATE_NAME)
        self.assertIn("#1", anomaly.message)
        self.assertIn("#6", anomaly.message)
        self.assertEqual(Device.objects.filter(name="rtr-01").count(), 2)


class NetBoxClientErrorTests(TestCase):
    def setUp(self):
        self.sources = FakeSources(devices=[nb_device(1, "rtr-01")])

    def assert_no_token(self, exc):
        self.assertNotIn(TOKEN, str(exc))
        self.assertNotIn("secret-value", str(exc))

    def test_http_error_is_reported_without_token(self):
        self.sources.netbox_handler = lambda r, p: (500, {"detail": TOKEN})
        with self.assertRaises(SourceUnavailable) as ctx:
            self.sources.netbox().fetch_devices()
        self.assertIn("HTTP 500", str(ctx.exception))
        self.assert_no_token(ctx.exception)

    def test_authentication_error(self):
        self.sources.netbox_handler = lambda r, p: (403, {"detail": "Invalid token"})
        with self.assertRaises(IntegrationError) as ctx:
            self.sources.netbox().fetch_devices()
        self.assertIn("HTTP 403", str(ctx.exception))

    def test_redirect_is_never_followed(self):
        self.sources.netbox_handler = lambda r, p: (302, {})
        with self.assertRaises(IntegrationError) as ctx:
            self.sources.netbox().fetch_devices()
        self.assertIn("redirection", str(ctx.exception))
        hosts = {c["url"].split("/")[2] for c in self.sources.transport.calls}
        self.assertEqual(hosts, {NB_HOST})

    def test_timeout_and_connection_errors(self):
        for error in (requests.Timeout(f"lecture {TOKEN}"), requests.ConnectionError(TOKEN)):
            def handler(request, params, error=error):
                raise error
            self.sources.netbox_handler = handler
            with self.assertRaises(SourceUnavailable) as ctx:
                self.sources.netbox().fetch_devices()
            self.assert_no_token(ctx.exception)

    def test_non_json_and_unexpected_format(self):
        self.sources.netbox_handler = lambda r, p: (200, "<html>")
        with self.assertRaises(IncompleteData):
            self.sources.netbox().fetch_devices()
        self.sources.netbox_handler = lambda r, p: (200, {"results": "x"})
        with self.assertRaises(IncompleteData):
            self.sources.netbox().fetch_devices()

    def test_interrupted_pagination_returns_nothing(self):
        devices = [nb_device(i, f"d{i}") for i in range(1, 6)]

        def handler(request, params):
            if int(params.get("offset", 0)) >= 2:
                return 503, {}
            return 200, {"count": 5, "results": devices[:2],
                         "next": "http://netbox.test.invalid/api/dcim/devices/?limit=2&offset=2"}

        self.sources.netbox_handler = handler
        with self.assertRaises(SourceUnavailable):
            self.sources.netbox().fetch_devices()

    def test_url_with_credentials_is_refused(self):
        from integrations.services.common import SourceNotConfigured
        with self.assertRaises(SourceNotConfigured):
            NetBoxClient("http://user:pass@netbox.invalid", TOKEN)
        with self.assertRaises(SourceNotConfigured):
            NetBoxClient("ftp://netbox.invalid", TOKEN)
        with self.assertRaises(SourceNotConfigured):
            NetBoxClient("http://netbox.invalid", "")

    def test_repr_never_contains_token(self):
        self.assertNotIn(TOKEN, repr(self.sources.netbox()))

    def test_default_session_uses_timeouts(self):
        client = NetBoxClient("http://netbox.invalid", TOKEN, timeout=7)
        with mock.patch.object(client.session, "get", side_effect=requests.Timeout()) as get:
            with self.assertRaises(SourceUnavailable):
                client.fetch_sites()
        self.assertEqual(get.call_args.kwargs["timeout"], (7.0, 7.0))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
