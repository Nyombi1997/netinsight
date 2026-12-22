from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from django.urls import reverse

from configurations.diff import compute_diff
from configurations.masking import mask_lines
from configurations.queries import change_queryset
from configurations.summary import UNKNOWN
from core.testing import DemoPortalTestCase
from dashboard.charts import dashboard_specs
from dashboard.metrics import build_dashboard
from devices.views import _csv_safe
from integrations.demo.dataset import build_dataset
from integrations.models import SourceState


class ClassificationTests(SimpleTestCase):
    def test_classification_on_masked_commands(self):
        new = mask_lines(["interface Gi1/0", " description client", " speed 50", " no shutdown",
                          "vlan 310", "ip route 192.0.2.0 255.255.255.0 Null0",
                          "access-list 10 permit any", "enable secret FAKE-CANARY", "opaque directive"])
        result = compute_diff([], new.lines)
        self.assertEqual({row[0].split(" · ")[0] for row in result.summary}, {
            "Interface", "Description", "Débit", "État administratif", "VLAN", "Route", "ACL",
            "Authentification", UNKNOWN})
        self.assertNotIn("FAKE-CANARY", str(result))

    def test_acl_scope_is_required(self):
        rows = compute_diff(["ip access-list extended WAN"], [
            "ip access-list extended WAN", " permit ip any any", "!", " deny ip any any"]).summary
        self.assertIn(("ACL", "—", "Règle", 1), rows)
        self.assertIn((UNKNOWN, "—", "Ligne", 2), rows)

    def test_different_interfaces_are_not_paired(self):
        rows = compute_diff(["interface A", " speed 30"], ["interface B", " speed 50"]).summary
        self.assertIn(("Débit · interface A", "30 Mbps", "—", 1), rows)
        self.assertIn(("Débit · interface B", "—", "50 Mbps", 1), rows)

    def test_unique_interface_context(self):
        rows = compute_diff(["interface Gi1", " bandwidth 30000", " shutdown"],
                            ["interface Gi1", " bandwidth 50000", " no shutdown"]).summary
        self.assertIn(("Débit · interface Gi1", "30000 kbit/s", "50000 kbit/s", 1), rows)
        self.assertIn(("État administratif · interface Gi1", "Désactivé", "Activé", 1), rows)

    def test_csv_leading_spaces(self):
        for value in ["  =1", "\n+1", "\t@x", "-123"]:
            self.assertEqual(_csv_safe(value), "'" + value)

    def test_injected_reference(self):
        anchor = datetime(2027, 3, 5, 15, tzinfo=timezone.utc)
        data = build_dataset(anchor)
        ages = [(anchor.timestamp() - commit.timestamp) / 3600 for commit in data.commits]
        self.assertTrue(all(age >= 0 for age in ages))
        for start, end in [(0, 24), (24, 168), (168, 720), (720, 5000)]:
            self.assertTrue(any(start <= age < end for age in ages))


class ReleaseTests(DemoPortalTestCase):
    def test_aggregation_in_local_time(self):
        version = change_queryset(self.admin).latest("committed_at")
        now = version.committed_at + timedelta(minutes=15)
        for key in ["24h", "aujourdhui", "7j", "30j", "90j", "12m"]:
            data = build_dashboard(self.admin, {"periode": key}, now)
            series = data["charts"]["changes_per_day"]
            self.assertEqual(sum(series["values"]), data["period_counts"]["changes"])
            if key == "24h":
                self.assertIn((version.committed_at + timedelta(hours=1)).strftime("%d/%m %Hh"), series["labels"])
                self.assertGreater(sum(series["values"]), 0)
            if key == "12m":
                self.assertEqual(len(series["labels"]), 12)

    def test_disabled_demo_does_not_serve_series(self):
        with self.settings(DEMO_MODE=False):
            specs = dashboard_specs(build_dashboard(self.admin, {}))
            for spec in specs.values():
                self.assertTrue(spec["unavailable"])
                self.assertEqual(spec["labels"], [])
                self.assertTrue(all(not series["data"] for series in spec["datasets"]))

    def test_unavailable_sources_are_not_zero(self):
        SourceState.objects.update(last_success_at=None)
        data = build_dashboard(self.admin, {})
        self.assertFalse(data["trace"])
        self.assertTrue(all(k["value"] is None for k in data["kpis_primary"] + data["kpis_secondary"]))
        self.assertTrue(dashboard_specs(data)["outcomes"]["unavailable"])
        self.assertContains(self.client_for(self.reader).get("/"), "Indisponible")

    def test_trace_drilldown(self):
        client = self.client_for(self.engineer)
        data = build_dashboard(self.engineer, {"periode": "tout"})
        self.assertGreaterEqual(len(data["trace"]), 4)
        for label, number, link in data["trace"]:
            response = client.get(link)
            self.assertEqual(response.status_code, 200)
            if "distincts" in label:
                queryset = response.context["page_obj"].paginator.object_list
                self.assertEqual(queryset.order_by().values("attribution__operator").distinct().count(), number)
            else:
                self.assertEqual(response.context["totals"]["changes"], number)

    def test_model_ticket_and_export_permissions(self):
        url = reverse("configurations:changes")
        model = change_queryset(self.admin).filter(review__isnull=True, device__device_type__isnull=False).first().device.device_type_id
        params = {"periode":"tout", "modele":model, "sans_ticket":"1"}
        response = self.client_for(self.engineer).get(url, params)
        self.assertContains(response, "Filtres avancés")
        self.assertTrue(response.context["page_obj"])
        for version in response.context["page_obj"]:
            self.assertEqual(version.device.device_type_id, model)
            self.assertFalse(getattr(getattr(version, "review", None), "ticket_reference", ""))
        for user, expected in [(self.reader, 403), (self.engineer, 200), (self.admin, 200)]:
            export = self.client_for(user).get(url, dict(params, export="csv"))
            self.assertEqual(export.status_code, expected)
            if expected == 200:
                self.assertEqual(len(export.content.splitlines()), response.context["totals"]["changes"] + 1)

    def test_timeline_scope(self):
        device = change_queryset(self.admin).filter(attribution__level="confirmed").first().device
        url = reverse("devices:detail", args=[device.pk])
        for user in [self.admin, self.engineer, self.reader]:
            response = self.client_for(user).get(url, {"evenement":"confirmed"})
            events = response.context["timeline"]
            self.assertTrue(events)
            if user == self.reader:
                self.assertNotIn("Attribution", {e[2] for e in events})
            else:
                self.assertEqual({e[2] for e in events}, {"Attribution"})

    @patch("builtins.input", return_value="non")
    def test_refused_refresh(self, prompt):
        with self.assertRaisesMessage(CommandError, "annulé"):
            call_command("seed_demo", reset=True)
        prompt.assert_called_once()
