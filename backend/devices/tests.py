"""Tests : inventaire, filtres, tri, export CSV, périmètres et analyse par zone."""

import csv
import io

from django.urls import reverse

from accounts.models import UserProfile
from accounts.roles import ENGINEER
from audit.models import AuditEvent
from core.testing import DemoPortalTestCase
from devices.models import Device, Region
from devices.views import _csv_safe


class InventoryTests(DemoPortalTestCase):
    seed_activity = False

    def test_list_pagination_sort_and_filters(self):
        client = self.client_for(self.reader)
        url = reverse("devices:list")
        response = client.get(url, {"par_page": 25})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["page_obj"].object_list), 25)
        names = [d.name for d in client.get(url, {"tri": "-nom", "par_page": 100}).context["page_obj"]]
        self.assertEqual(names, sorted(names, reverse=True))
        region = Region.objects.order_by("pk").first()
        page = client.get(url, {"region": region.pk, "supervision": "oui", "par_page": 100}).context["page_obj"]
        self.assertTrue(all(d.site.region_id == region.pk and d.in_oxidized for d in page))
        page = client.get(url, {"collecte": "failure"}).context["page_obj"]
        self.assertEqual(page.paginator.count, 2)
        page = client.get(url, {"q": "192.0.2."}).context["page_obj"]
        self.assertTrue(all(str(d.primary_ip).startswith("192.0.2.") for d in page))

    def test_unknown_sort_is_ignored(self):
        response = self.client_for(self.reader).get(reverse("devices:list"), {"tri": "password"})
        self.assertEqual(response.status_code, 200)

    def test_export_requires_permission(self):
        response = self.client_for(self.reader).get(reverse("devices:export"))
        self.assertEqual(response.status_code, 403)
        self.assertNotContains(self.client.get(reverse("devices:list")), "Exporter (CSV)")

    def test_export_is_filtered_and_audited(self):
        response = self.client_for(self.engineer).get(reverse("devices:export"), {"collecte": "failure",
                                                                                 "q": "recherche"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(rows[0][0], "Nom")
        event = AuditEvent.objects.get(action="export")
        self.assertEqual(event.username, "t-ingenieur")
        self.assertNotIn("recherche", str(event.details.get("filtres")))

    def test_csv_formula_injection_is_neutralised(self):
        self.assertEqual(_csv_safe("=HYPERLINK(1)"), "'=HYPERLINK(1)")
        self.assertEqual(_csv_safe("+cmd"), "'+cmd")
        self.assertEqual(_csv_safe("rtr-01"), "rtr-01")

    def test_device_sheet_tabs_follow_permissions(self):
        device = Device.objects.filter(in_oxidized=True).first()
        reader_tabs = [t["key"] for t in self.client_for(self.reader)
                       .get(reverse("devices:detail", args=[device.pk])).context["tabs"]]
        self.assertNotIn("configuration", reader_tabs)
        self.assertNotIn("comparaison", reader_tabs)
        engineer_tabs = [t["key"] for t in self.client_for(self.engineer)
                         .get(reverse("devices:detail", args=[device.pk])).context["tabs"]]
        self.assertIn("comparaison", engineer_tabs)
        self.assertEqual(self.client.get(reverse("devices:tab", args=[device.pk, "inconnu"])).status_code, 404)

    def test_missing_values_are_explicit(self):
        device = Device.objects.filter(primary_ip__isnull=True).first()
        response = self.client_for(self.reader).get(reverse("devices:detail", args=[device.pk]))
        self.assertContains(response, "non renseignée")

    def test_scope_restricts_devices(self):
        region = Region.objects.order_by("pk").first()
        scoped = self.make_user("t-perimetre", ENGINEER)
        UserProfile.objects.create(user=scoped).allowed_regions.add(region)
        client = self.client_for(scoped)
        page = client.get(reverse("devices:list"), {"par_page": 100}).context["page_obj"]
        self.assertTrue(all(d.site.region_id == region.pk for d in page))
        outside = Device.objects.exclude(site__region=region).first()
        self.assertEqual(client.get(reverse("devices:detail", args=[outside.pk])).status_code, 404)

    def test_scoped_zone_and_notifications(self):
        from integrations.models import SyncAnomaly

        region = Region.objects.first()
        profile = UserProfile.objects.create(user=self.engineer)
        profile.allowed_regions.add(region)
        outside = Device.objects.exclude(site__region=region).filter(site__region__isnull=False).first()
        client = self.client_for(self.engineer)
        self.assertEqual(client.get(reverse("devices:region", args=[outside.site.region_id])).status_code, 404)
        self.assertEqual(client.get(reverse("devices:site", args=[outside.site_id])).status_code, 404)
        items = client.get(reverse("core:notifications")).json()["items"]
        opened = sum(i["count"] for i in items if i["url"] == reverse("devices:anomalies"))
        self.assertEqual(opened, SyncAnomaly.objects.filter(is_open=True, device__site__region=region).count())

    def test_backups_anomalies_and_zones(self):
        client = self.client_for(self.reader)
        response = client.get(reverse("devices:backups"), {"statut": "failure"})
        self.assertEqual(response.context["page_obj"].paginator.count, 2)
        self.assertEqual(response.context["counts"]["success"], 37)
        self.assertEqual(client.get(reverse("devices:anomalies")).status_code, 200)
        zones = client.get(reverse("devices:zones"))
        named = [r for r in zones.context["rows"] if r["id"]]
        self.assertEqual(len(named), 6)  # + un groupe « Non renseigné » (équipement sans site)
        self.assertEqual(sum(r["total"] for r in zones.context["rows"]),
                         Device.objects.exclude(status="archived").count())
        region = Region.objects.order_by("pk").first()
        self.assertEqual(client.get(reverse("devices:region", args=[region.pk])).status_code, 200)
        site = region.sites.first()
        self.assertEqual(client.get(reverse("devices:site", args=[site.pk])).status_code, 200)

    def test_anonymous_is_redirected(self):
        response = self.client.get(reverse("devices:list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/connexion/", response["Location"])
