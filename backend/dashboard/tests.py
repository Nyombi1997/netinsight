"""Tests : indicateurs du tableau de bord, cohérence métier et filtres."""

from django.urls import reverse

from core.testing import DemoPortalTestCase
from dashboard.metrics import build_dashboard
from devices.models import Device, Region


def kpis(data):
    return {k["key"]: k for k in data["kpis_primary"] + data["kpis_secondary"]}


class DashboardMetricsTests(DemoPortalTestCase):
    seed_activity = False

    def test_business_coherence_of_the_demo(self):
        data = kpis(build_dashboard(self.admin, {"periode": "tout"}))
        self.assertEqual(data["total"]["value"], Device.objects.exclude(status="archived").count())
        self.assertEqual(data["sites"]["value"], 73)
        # 37 succès Oxidized (dernier résultat des sources) ...
        self.assertEqual(data["ox_success"]["value"], 37)
        self.assertEqual(data["ox_failure"]["value"], 2)
        # ... différents des 34 équipements au statut consolidé « Succès ».
        self.assertEqual(Device.objects.filter(status="success").count(), 34)
        # Taux calculé sur les résultats Oxidized concernés, pas sur le parc.
        self.assertAlmostEqual(float(data["success_rate"]["value"]), round(100 * 37 / 39, 1), places=1)

    def test_unmonitored_devices_are_not_failures(self):
        data = kpis(build_dashboard(self.admin, {"periode": "tout"}))
        unmonitored = Device.objects.filter(status="unmonitored").count()
        self.assertGreater(unmonitored, 100)
        self.assertEqual(data["ox_failure"]["value"], Device.objects.filter(status="failure").count())
        self.assertNotEqual(data["ox_failure"]["value"], unmonitored)

    def test_region_filter_restricts_indicators(self):
        region = Region.objects.order_by("pk").first()
        data = kpis(build_dashboard(self.admin, {"periode": "tout", "region": str(region.pk)}))
        expected = Device.objects.exclude(status="archived").filter(site__region=region).count()
        self.assertEqual(data["total"]["value"], expected)
        self.assertIn(f"region={region.pk}", data["total"]["url"])

    def test_cards_link_to_filtered_lists(self):
        data = kpis(build_dashboard(self.admin, {}))
        self.assertIn(reverse("devices:list"), data["total"]["url"])
        self.assertIn("jamais_sauvegarde=1", data["never_saved"]["url"])

    def test_pages_and_json_endpoint(self):
        client = self.client_for(self.reader)
        response = client.get(reverse("dashboard"), {"periode": "30j"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tableau de bord")
        payload = client.get(reverse("dashboard_data"), {"periode": "30j"}).json()
        self.assertEqual(len(payload["kpis"]), 12)
        self.assertIn("changes_per_day", payload["specs"])
        self.assertNotIn("DEMO-NOT-A-SECRET", str(payload))

    def test_user_without_profile_gets_explanation(self):
        response = self.client_for(self.nobody).get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/no_role.html")
        self.assertEqual(self.client.get(reverse("dashboard_data")).status_code, 403)

    def test_invalid_period_falls_back(self):
        response = self.client_for(self.reader).get(reverse("dashboard"), {"periode": "perso", "du": "n'importe",
                                                                         "au": "quoi"})
        self.assertEqual(response.status_code, 200)

    def test_polling_does_not_renew_an_idle_session(self):
        from django.conf import settings

        client = self.client_for(self.reader)
        for url in ("dashboard_data", "core:notifications"):
            response = client.get(reverse(url))
            self.assertNotIn(settings.SESSION_COOKIE_NAME, response.cookies)
            self.assertIn("no-store", response["Cache-Control"])
        self.assertIn(settings.SESSION_COOKIE_NAME, client.get(reverse("dashboard")).cookies)

    def test_dashboard_matches_change_filters_and_oxidized_rate(self):
        from configurations.queries import change_queryset, filter_changes

        payload = self.client_for(self.engineer).get(reverse("dashboard_data"), {"periode": "tout"}).json()
        self.assertEqual(payload["specs"]["outcomes"]["center"], 94.87)
        self.assertEqual(payload["specs"]["outcomes"]["datasets"][0]["data"], [37, 2])
        expected = filter_changes(change_queryset(self.engineer), {"hors_horaires": "detection"})
        self.assertEqual(sum(payload["specs"]["hours"]["datasets"][1]["data"]), expected.count())
        self.assertEqual(payload["off_hours"]["detected"], expected.count())
        self.assertIn("Dernière synchronisation", payload["panels"]["state"])

    def test_region_drilldown(self):
        region = Region.objects.first()
        data = kpis(build_dashboard(self.reader, {"region": region.pk}))
        client = self.client_for(self.reader)
        anomalies = client.get(data["anomalies"]["url"]).context["page_obj"]
        self.assertEqual(anomalies.paginator.count, data["anomalies"]["value"])
        zones = client.get(data["sites"]["url"]).context["rows"]
        self.assertEqual([row["id"] for row in zones], [region.pk])


class OverviewPresentationTests(DemoPortalTestCase):
    def test_navigation_respects_permissions(self):
        for user in (self.reader, self.admin):
            response = self.client_for(user).get(reverse("dashboard"))
            self.assertContains(response, 'id="sidebar"', count=1)
            self.assertContains(response, "Vue d’ensemble")
            self.assertEqual(reverse("accounts:users") in response.content.decode(),
                             user.has_perm("accounts.manage_users"))

    def test_refresh_uses_same_five_metrics(self):
        client = self.client_for(self.admin)
        page = client.get(reverse("dashboard"))
        self.assertEqual([k["key"] for k in page.context["overview"]],
                         ["total", "sites", "supervised", "success_rate", "anomalies"])
        panels = client.get(reverse("dashboard_data")).json()["panels"]
        self.assertEqual(panels["summary"].count('class="metric '), 5)
        for source in ("NetBox", "Oxidized", "Git"):
            self.assertIn(source, panels["state"])

    def test_source_error_summary_omits_internal_message(self):
        from integrations.models import SourceState

        SourceState.objects.update(last_status="failed", last_error="internal-test-sentinel")
        client = self.client_for(self.admin)
        page = client.get(reverse("dashboard"))
        self.assertContains(page, "À vérifier")
        self.assertNotContains(page, "internal-test-sentinel")
        payload = client.get(reverse("dashboard_data")).json()
        self.assertIn("Échec de la synchronisation", payload["panels"]["state"])
        self.assertNotIn("internal-test-sentinel", str(payload))
