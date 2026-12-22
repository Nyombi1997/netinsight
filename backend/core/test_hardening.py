import uuid
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import OperationalError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ENGINEER, READER, set_role
from audit.models import AuditEvent
from audit.services import log_event
from configurations.masking import MaskingBlocked, mask_config
from core.environment import demo_refusal_reason


class SyntheticTests(SimpleTestCase):
    def test_sensitive_formats(self):
        for directive in ("enable secret 9", "tunnel-group a ipsec-attributes pre-shared-key",
                          "snmp-server community", "set system login encrypted-password",
                          "radius-server shared-key cipher", "/ppp secret add password=",
                          "http_header Authorization: Bearer", "api_token=", "preshared=",
                          "ppp chap password 0", "tacacs-server key 7", "auth_pwd="):
            marker = uuid.uuid4().hex
            with self.subTest(directive=directive):
                self.assertNotIn(marker, mask_config(f"{directive} {marker}".encode()).text)

    def test_git_paths_and_references(self):
        from configurations.gitreader import is_valid_path
        from integrations.services.common import SourceNotConfigured
        from integrations.services.gitrepo import GitRepository

        for path in ("a/.git/config", "a:b", "s/../x"):
            self.assertFalse(is_valid_path(path))
        for ref in ("HEAD~2", "HEAD^{tree}", "a..b", "--all"):
            with self.assertRaises(SourceNotConfigured):
                GitRepository("/tmp", ref)

    def test_uncertain_formats(self):
        for raw in (b"token: |\n hidden", b"-----BEGIN RSA PRIVATE KEY-----\n-----END CERTIFICATE-----",
                    b"fetch https://test.invalid/a?x=hidden", b"\xff", b"private_key <<EOF\nx"):
            with self.assertRaises(MaskingBlocked):
                mask_config(raw)

    @override_settings(APP_ENV="staging", DEMO_MODE=True)
    def test_unknown_environment(self):
        self.assertTrue(demo_refusal_reason())


class BoundaryTests(TestCase):
    def test_probes(self):
        for probe in ("live", "ready"):
            response = self.client.get(f"/health/{probe}/")
            self.assertEqual(response.json(), {"ok": True})
            self.assertIn("no-store", response["Cache-Control"])
        with patch("core.health.connection.cursor", side_effect=OperationalError("internal")):
            response = self.client.get("/health/ready/")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"ok": False})
            self.assertEqual(self.client.get("/health/live/").status_code, 200)

    def test_poll_and_expiration(self):
        user = get_user_model().objects.create_user("noc")
        set_role(user, READER)
        self.client.force_login(user)
        session = Session.objects.get(pk=self.client.session.session_key)
        for name in ("dashboard_data", "core:notifications"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(settings.SESSION_COOKIE_NAME, response.cookies)
        session.expire_date = timezone.now() - timedelta(seconds=1)
        session.save()
        self.assertEqual(self.client.get(reverse("dashboard_data")).status_code, 302)

    def test_csrf_and_profile_changes(self):
        user = get_user_model().objects.create_user("noc")
        set_role(user, ENGINEER)
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        url = reverse("configurations:search")
        self.assertEqual(client.get(url).status_code, 200)
        self.assertEqual(client.post(url, {"q": "test"}).status_code, 403)
        set_role(user, READER)
        self.assertEqual(client.get(url).status_code, 403)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.ACCESS_DENIED).exists())
        user.is_active = False
        user.save()
        user.is_active = True
        user.save()
        self.assertEqual(client.get(url).status_code, 302)
        user.is_active = False
        user.save()
        self.assertEqual(client.get(url).status_code, 302)

    def test_nested_details(self):
        marker = uuid.uuid4().hex
        event = log_event(AuditEvent.Action.EXPORT, details={"inner": {"api_key": marker}})
        self.assertNotIn(marker, str(event.details))

    @override_settings(TRUSTED_PROXY_IPS={"192.0.2.1"}, SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"))
    def test_proxy_boundary(self):
        for ip, expected in [("192.0.2.1", True), ("192.0.2.2", False)]:
            response = self.client.get("/health/live/", REMOTE_ADDR=ip, HTTP_X_FORWARDED_PROTO="https")
            self.assertEqual(response.wsgi_request.is_secure(), expected)
