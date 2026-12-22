"""Tests : journal d'audit, justifications, attribution, fenêtres et intervenants."""

from datetime import datetime, time, timedelta, timezone as dt_tz
from io import StringIO

from django.core.management import call_command
from django.db import DatabaseError, transaction
from django.test import RequestFactory, TestCase
from django.urls import reverse

from configurations.models import ConfigVersion
from core.testing import DemoPortalTestCase
from devices.models import Device

from . import reviews
from .attribution import correlate
from .models import (AuditEvent, ChangeAttribution, ChangeReview, ChangeReviewTransition, DeviceAccessEvent,
                     ImmutableRecordError, LogSource, MaintenanceWindow, Operator)
from .services import log_event


class AuditLogTests(TestCase):
    def test_events_are_immutable_through_django(self):
        event = log_event(AuditEvent.Action.EXPORT, username="x")
        event.message = "modifié"
        with self.assertRaises(ImmutableRecordError):
            event.save()
        with self.assertRaises(ImmutableRecordError):
            event.delete()

    def test_events_are_immutable_in_database(self):
        log_event(AuditEvent.Action.EXPORT, username="x")
        with self.assertRaises(DatabaseError), transaction.atomic():
            AuditEvent.objects.update(message="falsifié")
        with self.assertRaises(DatabaseError), transaction.atomic():
            AuditEvent.objects.all().delete()
        self.assertEqual(AuditEvent.objects.count(), 1)

    def test_sensitive_details_are_dropped(self):
        event = log_event(AuditEvent.Action.SEARCH_CONFIG, username="x",
                          details={"password": "p", "token": "t", "q": "terme", "type": "ip", "longueur": 5})
        self.assertEqual(event.details, {"type": "ip", "longueur": 5})

    def test_log_event_never_raises(self):
        request = RequestFactory().get("/")
        self.assertIsNotNone(log_event(AuditEvent.Action.EXPORT, request=request, details={"x": object()}))

    def test_admin_interface_is_read_only(self):
        from django.contrib import admin

        from .admin import AuditEventAdmin
        model_admin = AuditEventAdmin(AuditEvent, admin.site)
        request = RequestFactory().get("/")
        self.assertFalse(model_admin.has_change_permission(request))
        self.assertFalse(model_admin.has_delete_permission(request))
        self.assertFalse(model_admin.has_add_permission(request))


class MaintenanceWindowTests(TestCase):
    def test_overnight_window(self):
        window = MaintenanceWindow(name="nuit", weekdays="0,1,2,3,4,5,6", start_time=time(22), end_time=time(5))
        # Africa/Kinshasa = UTC+1
        self.assertTrue(window.covers(datetime(2026, 12, 10, 22, 30, tzinfo=dt_tz.utc)))   # 23:30 locale
        self.assertTrue(window.covers(datetime(2026, 12, 10, 2, 0, tzinfo=dt_tz.utc)))     # 03:00 locale
        self.assertFalse(window.covers(datetime(2026, 12, 10, 11, 0, tzinfo=dt_tz.utc)))   # 12:00 locale
        self.assertEqual(window.days_label, "Tous les jours")


class WorkflowTests(DemoPortalTestCase):
    seed_activity = False

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.version = ConfigVersion.objects.filter(device__isnull=False, commit__is_reachable=True).first()

    def test_reader_cannot_justify(self):
        self.client_for(self.reader)
        response = self.client.post(reverse("audit:justify", args=[self.version.pk]),
                                    {"ticket_reference": "CHG-1", "description": "x"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ChangeReview.objects.exists())

    def test_full_workflow_with_segregation(self):
        client = self.client_for(self.engineer)
        client.post(reverse("audit:justify", args=[self.version.pk]),
                    {"ticket_reference": "CHG-1044", "description": "Ajout VLAN client"})
        review = ChangeReview.objects.get(version=self.version)
        self.assertEqual((review.status, review.ticket_reference, review.declared_by), ("pending", "CHG-1044",
                                                                                         self.engineer))
        # Un ingénieur ne valide pas ; l'administrateur ne valide pas sa propre déclaration.
        self.assertEqual(client.post(reverse("audit:decide", args=[self.version.pk]),
                                     {"status": "validated"}).status_code, 403)
        with self.assertRaises(reviews.ReviewError):
            reviews.decide(self.version, self.engineer, "validated")
        # Rejet sans commentaire refusé
        with self.assertRaises(reviews.ReviewError):
            reviews.decide(self.version, self.admin, "rejected", "")
        self.client_for(self.admin).post(reverse("audit:decide", args=[self.version.pk]),
                                         {"status": "validated", "comment": "OK"})
        review.refresh_from_db()
        self.assertEqual(review.status, "validated")
        transitions = list(review.transitions.order_by("occurred_at").values_list("from_status", "to_status"))
        self.assertEqual(transitions, [("to_justify", "pending"), ("pending", "validated")])
        self.assertTrue(AuditEvent.objects.filter(action="justification").exists())
        self.assertTrue(AuditEvent.objects.filter(action="review_decision").exists())

    def test_admin_cannot_validate_own_declaration(self):
        reviews.justify(self.version, self.admin, "CHG-9", "auto")
        with self.assertRaisesMessage(reviews.ReviewError, "propre justification"):
            reviews.decide(self.version, self.admin, "validated")

    def test_invalid_ticket_is_refused(self):
        self.client_for(self.engineer).post(reverse("audit:justify", args=[self.version.pk]),
                                            {"ticket_reference": "<script>", "description": ""})
        self.assertFalse(ChangeReview.objects.exists())

    def test_transitions_are_immutable(self):
        reviews.justify(self.version, self.engineer, "CHG-3", "")
        transition = ChangeReviewTransition.objects.first()
        transition.comment = "modifié"
        with self.assertRaises(ImmutableRecordError):
            transition.save()

    def test_failed_audit_rolls_back_the_declaration(self):
        from unittest.mock import patch
        from django.core.exceptions import PermissionDenied

        with patch("audit.services.log_event", return_value=None), self.assertRaises(PermissionDenied):
            reviews.justify(self.version, self.engineer, "CHG-5", "")
        self.assertFalse(ChangeReview.objects.filter(version=self.version).exists())

    def test_review_list_counts(self):
        reviews.justify(self.version, self.engineer, "CHG-4", "")
        response = self.client_for(self.engineer).get(reverse("audit:reviews"), {"periode": "tout"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["counts"]["pending"], 1)
        response = self.client.get(reverse("audit:reviews"), {"periode": "tout", "justification": "pending"})
        self.assertEqual([v.pk for v in response.context["page_obj"]], [self.version.pk])

    def test_window_management_requires_admin(self):
        data = {"name": "Nuit", "days": ["0", "1"], "start_time": "22:00", "end_time": "04:00", "is_active": "on"}
        self.client_for(self.engineer)
        self.assertEqual(self.client.post(reverse("audit:window_add"), data).status_code, 403)
        self.client_for(self.admin)
        self.assertEqual(self.client.post(reverse("audit:window_add"), data).status_code, 302)
        window = MaintenanceWindow.objects.get(name="Nuit")
        self.assertEqual(window.weekdays, "0,1")
        self.assertTrue(AuditEvent.objects.filter(action="maintenance_window").exists())
        status = reviews.window_status(self.version)
        self.assertTrue(status["configured"])
        self.assertIsNone(status["intervention_inside"])

    def test_no_source_means_no_attribution(self):
        self.assertFalse(LogSource.objects.exists())
        self.assertEqual(correlate()["creees"], 0)
        response = self.client_for(self.engineer).get(reverse("configurations:change", args=[self.version.pk]))
        self.assertContains(response, "Source de journalisation non configurée")
        response = self.client.get(reverse("audit:operators"))
        self.assertContains(response, "Source de journalisation non configurée")


class AttributionTests(DemoPortalTestCase):
    seed_activity = False

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.source = LogSource.objects.create(name="TACACS test", kind="tacacs", is_enabled=True)
        cls.version = (ConfigVersion.objects.filter(device__isnull=False, commit__is_reachable=True)
                       .order_by("-committed_at").first())
        cls.alice = Operator.objects.create(display_name="Alice Test")
        cls.bob = Operator.objects.create(display_name="Bob Test")
        from .models import NetworkAccount
        cls.acc_a = NetworkAccount.objects.create(username="alice", operator=cls.alice)
        cls.acc_b = NetworkAccount.objects.create(username="bob", operator=cls.bob)

    def event(self, account, kind, minutes_before, n):
        return DeviceAccessEvent.objects.create(
            source=self.source, external_id=f"e{n}", occurred_at=self.version.committed_at - timedelta(minutes=minutes_before),
            device=self.version.device, device_name=self.version.device.name, account=account,
            account_name=account.username, kind=kind)

    def test_login_only_counts_device_and_site_without_confirming_a_change(self):
        self.event(self.acc_a, "login_success", 20, 1)
        response = self.client_for(self.engineer).get(reverse("audit:operators"),
                                                       {"periode": "tout", "agent": self.alice.pk})
        row, = response.context["rows"]
        self.assertEqual(row["devices"], 1)
        self.assertEqual(row["sites"], int(bool(self.version.device.site_id)))
        self.assertEqual(row["confirmed"], 0)

    def test_command_without_direct_link_is_correlated(self):
        self.event(self.acc_a, "login_success", 30, 1)
        command = self.event(self.acc_a, "config_command", 20, 2)
        correlate()
        attribution = ChangeAttribution.objects.get(version=self.version)
        self.assertEqual((attribution.level, attribution.operator, attribution.intervention_at),
                         ("correlated", self.alice, None))
        self.assertIn(command, attribution.events.all())
        self.assertTrue(attribution.evidence)

    def test_inconsistent_identity_is_not_confirmed(self):
        command = self.event(self.acc_a, "config_command", 10, 1)
        command.account_name = ""
        command.save(update_fields=["account_name"])
        correlate()
        attribution = ChangeAttribution.objects.get(version=self.version)
        self.assertEqual(attribution.level, "to_verify")
        self.assertIsNone(attribution.operator)
        self.assertIsNone(attribution.intervention_at)

    def test_demo_events_cannot_support_a_real_attribution(self):
        command = self.event(self.acc_a, "config_command", 10, 1)
        command.is_demo = True
        command.save(update_fields=["is_demo"])
        correlate()
        self.assertFalse(ChangeAttribution.objects.filter(version=self.version).exists())

    def test_command_and_conflicting_session_require_review(self):
        self.event(self.acc_a, "config_command", 15, 1)
        self.event(self.acc_b, "login_success", 30, 2)
        correlate()
        row = ChangeAttribution.objects.get(version=self.version)
        self.assertEqual(row.level, "to_verify")
        self.assertIsNone(row.intervention_at)
        self.assertEqual(row.events.count(), 2)

    def test_single_session_is_only_correlated(self):
        self.event(self.acc_a, "login_success", 30, 1)
        correlate()
        attribution = ChangeAttribution.objects.get(version=self.version)
        self.assertEqual(attribution.level, "correlated")
        self.assertIsNone(attribution.intervention_at)

    def test_several_accounts_must_be_verified(self):
        self.event(self.acc_a, "login_success", 30, 1)
        self.event(self.acc_b, "login_success", 25, 2)
        correlate()
        attribution = ChangeAttribution.objects.get(version=self.version)
        self.assertEqual((attribution.level, attribution.operator), ("to_verify", None))

    def test_events_outside_the_window_are_ignored(self):
        self.event(self.acc_a, "config_command", 60 * 24, 1)
        correlate(versions=ConfigVersion.objects.filter(pk=self.version.pk))
        self.assertFalse(ChangeAttribution.objects.filter(version=self.version).exists())
        response = self.client_for(self.engineer).get(reverse("configurations:change", args=[self.version.pk]))
        self.assertContains(response, "Non identifiée")

    def test_manual_attribution_is_never_overwritten(self):
        ChangeAttribution.objects.create(version=self.version, level="confirmed", method="manual", operator=self.bob)
        self.event(self.acc_a, "config_command", 10, 1)
        correlate()
        self.assertEqual(ChangeAttribution.objects.get(version=self.version).operator, self.bob)


class DemoActivityTests(DemoPortalTestCase):
    def test_demo_activity_is_flagged_and_idempotent(self):
        self.assertTrue(DeviceAccessEvent.objects.exists())
        self.assertFalse(DeviceAccessEvent.objects.filter(is_demo=False).exists())
        self.assertFalse(Operator.objects.filter(is_demo=False).exists())
        self.assertFalse(ChangeReview.objects.filter(is_demo=False).exists())
        levels = set(ChangeAttribution.objects.values_list("level", flat=True))
        self.assertTrue({"confirmed", "correlated", "to_verify"} <= levels, levels)
        statuses = set(ChangeReview.objects.values_list("status", flat=True))
        self.assertTrue({"pending", "validated", "rejected", "out_of_window", "not_applicable"} <= statuses)
        self.assertTrue(ConfigVersion.objects.filter(device__isnull=False, review__isnull=True).exists())
        # Les connexions au portail ne sont jamais simulées.
        self.assertFalse(AuditEvent.objects.filter(action__in=AuditEvent.CONNECTION_ACTIONS).exists())
        counts = (DeviceAccessEvent.objects.count(), ChangeAttribution.objects.count(), ChangeReview.objects.count())
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(counts, (DeviceAccessEvent.objects.count(), ChangeAttribution.objects.count(),
                                  ChangeReview.objects.count()))

    def test_operator_pages(self):
        client = self.client_for(self.engineer)
        response = client.get(reverse("audit:operators"), {"periode": "tout"})
        self.assertEqual(response.status_code, 200)
        rows = response.context["rows"]
        self.assertEqual(len(rows), 6)
        self.assertTrue(any(r["confirmed"] for r in rows))
        self.assertNotContains(response, "score")
        operator = Operator.objects.first()
        response = client.get(reverse("audit:operator_detail", args=[operator.pk]), {"periode": "tout"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client_for(self.reader).get(reverse("audit:operators")).status_code, 403)

    def test_journal_and_connections_are_admin_only(self):
        for url in (reverse("audit:journal"), reverse("audit:connections")):
            self.assertEqual(self.client_for(self.engineer).get(url).status_code, 403)
            self.assertEqual(self.client_for(self.admin).get(url).status_code, 200)

    def test_filters_on_intervenant_and_attribution(self):
        operator = Operator.objects.filter(attributions__level="confirmed").first()
        response = self.client_for(self.engineer).get(reverse("configurations:changes"),
                                                      {"periode": "tout", "intervenant": operator.pk})
        self.assertTrue(all(v.attribution.operator_id == operator.pk for v in response.context["page_obj"]))
        response = self.client.get(reverse("configurations:changes"), {"periode": "tout", "sans_attribution": "1"})
        for v in response.context["page_obj"]:
            self.assertTrue(not hasattr(v, "attribution") or v.attribution is None
                            or v.attribution.level == "unidentified")

    def test_network_connections_are_separate_and_filtered(self):
        url = reverse("audit:network_connections")
        self.assertEqual(self.client_for(self.reader).get(url).status_code, 403)
        event = DeviceAccessEvent.objects.filter(kind="login_failure").first()
        response = self.client_for(self.engineer).get(url, {
            "periode": "tout", "equipement": event.device_id, "evenement": event.kind,
            "agent": event.account.operator_id, "source": event.source.kind,
        })
        page = response.context["page_obj"]
        self.assertGreater(page.paginator.count, 0)
        self.assertEqual(page.paginator.count, response.context["counts"]["login_failure"])
        for item in page:
            self.assertEqual(item.device_id, event.device_id)
            self.assertEqual(item.kind, event.kind)
            self.assertEqual(item.account.operator_id, event.account.operator_id)
        self.assertNotContains(response, "DEMO-NOT-A-SECRET")

    def test_operator_history_can_be_paged_independently(self):
        op = Operator.objects.filter(attributions__isnull=False).first()
        response = self.client_for(self.engineer).get(reverse("audit:operator_detail", args=[op.pk]),
                                                       {"periode": "tout", "modifications": 2})
        page = response.context["changes"]
        self.assertEqual(page.number, min(2, page.paginator.num_pages))
        self.assertEqual(response.context["events_page"].number, 1)
        self.assertEqual(page.paginator.count, response.context["change_total"])
