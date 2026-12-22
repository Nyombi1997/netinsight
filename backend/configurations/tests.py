"""Tests : masquage, comparateur, lecteur Git, recherche et accès aux configurations."""

import io
import json

from django.db.models import Count
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from audit.models import AuditEvent
from core.testing import DemoPortalTestCase
from devices.models import Device

from . import readercore
from .diff import compute_diff, unified_rows
from .gitreader import ReaderError, is_valid_path, validate_ref
from .masking import MASK, MaskingBlocked, mask_config
from .models import ConfigVersion
from .reader_service import make_app

SECRET = "S3cr3t-Valeur-Test"


def masked(text):
    return mask_config(text.encode())


class MaskingTests(SimpleTestCase):
    def assert_hidden(self, text, *secrets):
        document = masked(text)
        joined = "\n".join(document.lines)
        for secret in secrets or (SECRET,):
            self.assertNotIn(secret, joined)
        self.assertIn(MASK, joined)
        return document

    def test_cisco_syntaxes(self):
        text = "\n".join([
            f"enable secret 5 {SECRET}",
            f"username admin privilege 15 secret 0 {SECRET}",
            f"snmp-server community {SECRET} ro",
            f"tacacs-server host 192.0.2.1 key 7 {SECRET}",
            f"radius-server key {SECRET}",
            f" ip ospf message-digest-key 1 md5 {SECRET}",
        ])
        document = self.assert_hidden(text)
        self.assertEqual(document.masked_values, 6)

    def test_juniper_syntaxes(self):
        text = "\n".join([
            f'    encrypted-password "{SECRET}";',
            f'    authentication-key "{SECRET}";',
            f'        secret "{SECRET}";',
            "snmp {",
            f"    community {SECRET} {{",
            "        authorization read-only;",
            "    }",
            "}",
        ])
        self.assert_hidden(text)

    def test_huawei_syntaxes(self):
        text = "\n".join([
            f" local-user admin password irreversible-cipher {SECRET}",
            f" snmp-agent community read cipher {SECRET}",
        ])
        document = self.assert_hidden(text)
        self.assertIn("irreversible-cipher", document.lines[0])

    def test_mikrotik_syntaxes(self):
        text = "\n".join([
            f'/user add name=admin password="{SECRET}"',
            f"/snmp community set [ find default=yes ] name={SECRET}",
            f"/interface wireless security-profiles set wpa2-pre-shared-key={SECRET}",
        ])
        self.assert_hidden(text)

    def test_multiline_private_key_is_masked(self):
        text = "\n".join(["crypto pki certificate chain TEST", "-----BEGIN RSA PRIVATE KEY-----",
                          "MIIBOgIBAAJBAK" + SECRET, "-----END RSA PRIVATE KEY-----", "hostname r1"])
        document = self.assert_hidden(text)
        self.assertEqual(len(document.lines), 5, "le nombre de lignes doit être conservé")
        self.assertEqual(document.lines[-1], "hostname r1")

    def test_unterminated_block_is_blocked(self):
        with self.assertRaises(MaskingBlocked):
            masked("-----BEGIN RSA PRIVATE KEY-----\nMIIBOgIBAAJBAK" + SECRET)

    def test_unknown_hash_format_is_blocked(self):
        with self.assertRaises(MaskingBlocked):
            masked("some-unknown-feature $6$abcdefgh$" + "x" * 40)

    def test_harmless_lines_are_kept(self):
        text = "ntp authentication-key 1 md5 [masqué]\nhostname core-1\ninterface Gi0/1\n description LIEN"
        document = masked(text.replace("[masqué]", SECRET))
        self.assertEqual(document.lines[1:], ["hostname core-1", "interface Gi0/1", " description LIEN"])

    def test_sensitive_continuations_are_never_returned(self):
        for sample in (
            'password="first\\\n' + SECRET + '"',
            'enable password 0 first ' + SECRET,
            'set password "first\nsecond\\"' + SECRET + '\nlast"',
            'snmp {\n community "first ' + SECRET + '" {\n }\n}',
            'snmp-agent usm-user v3 test authentication-mode sha ' + SECRET,
            '! api-token: ' + SECRET,
        ):
            with self.subTest(sample=sample[:8]):
                doc = self.assert_hidden(sample)
                self.assertEqual(len(doc.lines), len(sample.splitlines()))

    def test_ambiguous_content_is_blocked(self):
        for sample in ('password="abc', 'https://login:example@invalid', 'x' * 9000 + '\x00'):
            with self.assertRaises(MaskingBlocked):
                masked(sample)

    def test_binary_content_is_refused(self):
        with self.assertRaises(MaskingBlocked):
            mask_config(b"\x00\x01\x02binary")


class DiffTests(SimpleTestCase):
    OLD = ["hostname r1", "interface Gi0/1", " description ANCIEN", " bandwidth 1000", "vlan 10", "end"]
    NEW = ["hostname r1", "interface Gi0/1", " description NOUVEAU", " bandwidth 1000", "vlan 20", "vlan 30", "end"]

    def test_counts_and_line_numbers(self):
        result = compute_diff(self.OLD, self.NEW)
        self.assertEqual((result.added, result.removed), (3, 2))
        self.assertEqual(result.blocks, 2)
        replaced = [r for r in result.rows if r.kind == "replace"]
        self.assertEqual((replaced[0].old_no, replaced[0].new_no), (3, 3))
        inserted = [r for r in result.rows if r.kind == "insert"]
        self.assertEqual([r.new_no for r in inserted], [6])
        self.assertTrue(all(r.old_no is None for r in inserted))

    def test_intraline_highlight(self):
        result = compute_diff(["vlan 10"], ["vlan 20"])
        row = result.rows[0]
        self.assertIn("<del>", row.old_html)
        self.assertIn("<ins>", row.new_html)

    def test_content_is_escaped_and_mask_is_marked(self):
        result = compute_diff(["<script>x</script>"], [f"secret {MASK}"])
        html = "".join(str(r.old_html) + str(r.new_html) for r in result.rows)
        self.assertNotIn("<script>", html)
        self.assertIn('class="secret-mask"', html)

    def test_identical_versions(self):
        result = compute_diff(self.OLD, list(self.OLD))
        self.assertTrue(result.identical)
        self.assertEqual((result.added, result.removed), (0, 0))

    def test_unchanged_lines_are_folded(self):
        old = [f"line {i}" for i in range(40)]
        new = list(old)
        new[20] = "line changed"
        result = compute_diff(old, new)
        far = [r for r in result.rows if r.kind == "equal" and not r.ctx]
        self.assertTrue(far)
        self.assertEqual(sum(1 for r in result.rows if r.gap_start), 2)

    def test_unified_mode_orders_deletions_before_insertions(self):
        rows = unified_rows(compute_diff(["a", "b", "c"], ["a", "B", "c"]))
        kinds = [r.kind for r in rows]
        self.assertEqual(kinds, ["equal", "delete", "insert", "equal"])


class GitReferenceTests(SimpleTestCase):
    def test_paths(self):
        for path in ("rtr-01", "groupe/rtr-01"):
            self.assertTrue(is_valid_path(path), path)
        for path in ("", "../etc/passwd", "/etc/passwd", "a/../b", ".git/config", "HEAD:rtr", "a\\b", "a\nb"):
            self.assertFalse(is_valid_path(path), path)

    def test_refs(self):
        validate_ref("a" * 40, "rtr-01")
        for ref in ("HEAD", "main", "a" * 39, "--output=x", "A" * 40):
            with self.assertRaises(ReaderError):
                validate_ref(ref, "rtr-01")

    def test_search_query_validation(self):
        with self.assertRaises(readercore.QueryError):
            readercore.build_query("vlan", "5000")
        with self.assertRaises(readercore.QueryError):
            readercore.build_query("ip", "pas-une-ip")
        with self.assertRaises(readercore.QueryError):
            readercore.build_query("texte", "x")
        query = readercore.build_query("ip", "10.0.0.1")
        self.assertTrue(query.matches(" ip address 10.0.0.1 255.255.255.0"))
        self.assertFalse(query.matches(" ip address 10.0.0.12 255.255.255.0"))


def call_wsgi(app, method, path, token=None, body=None):
    payload = json.dumps(body or {}).encode()
    environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_LENGTH": str(len(payload)),
               "wsgi.input": io.BytesIO(payload)}
    if token:
        environ["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    status = {}

    def start_response(code, headers):
        status["code"] = int(code.split()[0])

    content = b"".join(app(environ, start_response))
    return status["code"], json.loads(content or b"{}")


class ReaderServiceTests(SimpleTestCase):
    def setUp(self):
        self.app = make_app(git_path="/nonexistent", token="jeton-de-test")

    def test_health_is_public(self):
        self.assertEqual(call_wsgi(self.app, "GET", "/health")[0], 200)

    def test_missing_repository_is_not_ready(self):
        self.assertEqual(call_wsgi(self.app, "GET", "/ready"), (503, {"ok": False}))

    def test_token_is_required(self):
        self.assertEqual(call_wsgi(self.app, "POST", "/read", body={"commit": "a" * 40, "path": "x"})[0], 401)
        self.assertEqual(call_wsgi(self.app, "POST", "/read", token="mauvais",
                                   body={"commit": "a" * 40, "path": "x"})[0], 401)

    def test_without_token_everything_is_refused(self):
        app = make_app(git_path="/nonexistent", token="")
        self.assertEqual(call_wsgi(app, "POST", "/read", body={"commit": "a" * 40, "path": "x"})[0], 503)

    def test_arbitrary_paths_are_refused(self):
        code, _ = call_wsgi(self.app, "POST", "/read", token="jeton-de-test",
                            body={"commit": "a" * 40, "path": "../../etc/passwd"})
        self.assertIn(code, (400, 422))


@override_settings(CONFIG_READER_MODE="remote", CONFIG_READER_URL="http://config-reader.invalid:8091",
                   CONFIG_READER_TOKEN="jeton-de-test")
class RemoteReaderTests(SimpleTestCase):
    def response(self, status, payload):
        from unittest import mock
        reply = mock.Mock(status_code=status)
        reply.json.return_value = payload
        return reply

    def test_masked_content_and_blocking(self):
        from unittest import mock

        from .reader import RemoteReader
        reader = RemoteReader()
        with mock.patch.object(reader.session, "post", return_value=self.response(
                200, {"lines": ["hostname r1", f"secret {MASK}"], "masked_values": 1})):
            document = reader.read("a" * 40, "r1")
        self.assertEqual(document.masked_values, 1)
        with mock.patch.object(reader.session, "post", return_value=self.response(422, {"blocked": "bloqué"})):
            with self.assertRaises(MaskingBlocked):
                reader.read("a" * 40, "r1")

    def test_second_mask_at_service_boundary(self):
        from unittest.mock import patch
        from uuid import uuid4
        from .reader import RemoteReader

        reader = RemoteReader()
        marker = uuid4().hex
        line = f"api_token={marker}"
        with patch.object(reader, "_post", return_value={"lines": [line]}):
            self.assertNotIn(marker, reader.read("a" * 40, "r1").text)
        payload = {"results": [{"path": "r1", "line": 1, "excerpt": line}]}
        with patch.object(reader, "_post", return_value=payload):
            result = reader.search("a" * 40, ["r1"], readercore.build_query("texte", "api"), 5, 2)
            self.assertNotIn(marker, str(result))

    def test_invalid_service_response_is_not_reflected(self):
        from unittest import mock
        from .reader import ReaderUnavailable, RemoteReader

        reader = RemoteReader()
        with mock.patch.object(reader.session, "post", return_value=self.response(422, {"blocked": SECRET})):
            with self.assertRaises(MaskingBlocked) as error:
                reader.read("a" * 40, "r1")
            self.assertNotIn(SECRET, str(error.exception))
        with mock.patch.object(reader.session, "post", return_value=self.response(200, [SECRET])):
            with self.assertRaises(ReaderUnavailable):
                reader.read("a" * 40, "r1")

    def test_unreachable_service_is_reported(self):
        import requests
        from unittest import mock

        from .reader import ReaderUnavailable, RemoteReader
        reader = RemoteReader()
        with mock.patch.object(reader.session, "post", side_effect=requests.ConnectionError("x")):
            with self.assertRaises(ReaderUnavailable):
                reader.read("a" * 40, "r1")

    @override_settings(CONFIG_READER_TOKEN="")
    def test_missing_token_is_unavailable(self):
        from .reader import ReaderUnavailable, RemoteReader
        with self.assertRaises(ReaderUnavailable):
            RemoteReader()


class ConfigurationViewTests(DemoPortalTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.device = (Device.objects.annotate(n=Count("config_versions"))
                      .filter(n__gte=3).order_by("-n", "pk").first())
        cls.latest = (ConfigVersion.objects.filter(device=cls.device, commit__is_reachable=True)
                      .exclude(change_type="deleted").order_by("-committed_at").first())

    def test_canary_never_reaches_admin_or_engineer(self):
        from unittest.mock import patch
        from uuid import uuid4

        marker = uuid4().hex
        raw = f"hostname test\napi_token={marker}\n".encode()
        urls = [reverse("devices:tab", args=[self.device.pk, tab])
                for tab in ("configuration", "comparaison")]
        urls += [reverse("configurations:version", args=[self.latest.pk]),
                 reverse("core:notifications"), reverse("dashboard_data")]
        with patch("configurations.gitreader.GitBlobReader.read", return_value=raw):
            for user in (self.engineer, self.admin):
                client = self.client_for(user)
                for url in urls:
                    response = client.get(url)
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn(marker.encode(), response.content)
                    self.assertIn("no-store", response["Cache-Control"])
                response = client.post(reverse("configurations:search"), {"q": marker})
                self.assertNotIn(marker.encode(), response.content)
        self.assertFalse(AuditEvent.objects.filter(details__icontains=marker).exists())

    @override_settings(APP_ENV="production", DEMO_MODE=False)
    def test_production_rejects_demo_database(self):
        from django.core.management import call_command, CommandError
        with self.assertRaises(CommandError):
            call_command("check_portal_data")

    def test_reader_cannot_see_content_or_diff(self):
        client = self.client_for(self.reader)
        for tab in ("configuration", "versions", "comparaison"):
            response = client.get(reverse("devices:tab", args=[self.device.pk, tab]))
            self.assertEqual(response.status_code, 403, tab)
        self.assertEqual(client.get(reverse("configurations:version", args=[self.latest.pk])).status_code, 403)
        self.assertEqual(client.get(reverse("configurations:search")).status_code, 403)
        self.assertTrue(AuditEvent.objects.filter(action="access_denied", username="t-lecteur").exists())

    def test_engineer_sees_masked_configuration_only(self):
        response = self.client_for(self.engineer).get(reverse("devices:tab", args=[self.device.pk, "configuration"]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(MASK, content)
        self.assertIn("hostname", content)
        self.assertNotIn("DEMO-NOT-A-SECRET", content)
        self.assertNotIn("$1$DEMO$", content)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertTrue(AuditEvent.objects.filter(action="view_config", username="t-ingenieur").exists())

    def test_content_and_exports_require_a_successful_audit_write(self):
        from unittest.mock import patch

        client = self.client_for(self.engineer)
        with patch("audit.services.log_event", return_value=None):
            for url in (reverse("configurations:version", args=[self.latest.pk]),
                        reverse("devices:tab", args=[self.device.pk, "comparaison"]),
                        reverse("devices:export")):
                self.assertEqual(client.get(url).status_code, 403)
            self.assertEqual(client.post(reverse("configurations:search"), {"q": "vlan"}).status_code, 403)

    def test_comparator_defaults_to_previous_version(self):
        url = reverse("devices:tab", args=[self.device.pk, "comparaison"])
        response = self.client_for(self.engineer).get(url, {"a": self.latest.pk})
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.context["old"])
        self.assertEqual(response.context["new"], self.latest)
        diff = response.context["diff"]
        self.assertEqual((diff.added, diff.removed), (self.latest.lines_added, self.latest.lines_removed))
        content = response.content.decode()
        self.assertNotIn("DEMO-NOT-A-SECRET", content)
        self.assertIn('data-diff-view="split"', content)
        self.assertTrue(AuditEvent.objects.filter(action="view_diff", username="t-ingenieur").exists())

    def test_comparator_any_two_versions_and_first_version(self):
        versions = list(ConfigVersion.objects.filter(device=self.device, commit__is_reachable=True)
                        .exclude(change_type="deleted").order_by("committed_at"))
        url = reverse("devices:tab", args=[self.device.pk, "comparaison"])
        client = self.client_for(self.engineer)
        response = client.get(url, {"de": versions[-1].pk, "a": versions[0].pk})
        self.assertEqual(response.context["old"], versions[0], "la version la plus ancienne est à gauche")
        response = client.get(url, {"a": versions[0].pk})
        self.assertTrue(response.context["first_version"])
        self.assertContains(response, "Aucune version précédente")

    def test_comparator_refuses_foreign_versions(self):
        other = ConfigVersion.objects.exclude(device=self.device).filter(device__isnull=False).first()
        url = reverse("devices:tab", args=[self.device.pk, "comparaison"])
        client = self.client_for(self.engineer)
        self.assertEqual(client.get(url, {"a": other.pk}).status_code, 404)
        self.assertEqual(client.get(url, {"a": self.latest.pk, "de": other.pk}).status_code, 404)

    @override_settings(CONFIG_READER_MODE="disabled")
    def test_disabled_reader_shows_explicit_message(self):
        response = self.client_for(self.engineer).get(reverse("configurations:version", args=[self.latest.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "désactivée")
        self.assertIsNone(response.context["document"])

    def test_search_finds_clients_and_never_secrets(self):
        client = self.client_for(self.engineer)
        url = reverse("configurations:search")
        response = client.post(url, {"type": "client", "q": "CLIENT-ALPHA"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["rows"])
        first = response.context["rows"][0]
        self.assertIn("CLIENT-ALPHA", first["excerpt"])
        self.assertGreater(first["line"], 0)
        response = client.post(url, {"type": "texte", "q": "DEMO-NOT-A-SECRET"})
        self.assertEqual(response.context["rows"], [])
        self.assertNotContains(response, "DEMO-NOT-A-SECRET")
        events = AuditEvent.objects.filter(action="search_config")
        self.assertEqual(events.count(), 2)
        for event in events:
            self.assertNotIn("CLIENT-ALPHA", json.dumps(event.details))
            self.assertNotIn("DEMO-NOT-A-SECRET", json.dumps(event.details))

    def test_search_does_not_use_url_parameters(self):
        response = self.client_for(self.engineer).get(reverse("configurations:search"), {"q": SECRET})
        self.assertNotContains(response, SECRET)
        self.assertNotIn("rows", response.context)
        self.assertContains(response, 'method="post"')

    def test_automatic_selection_with_empty_left_selector(self):
        url = reverse("devices:tab", args=[self.device.pk, "comparaison"])
        response = self.client_for(self.engineer).get(url, {"de": "", "a": self.latest.pk})
        self.assertIsNotNone(response.context["old"])

    def test_search_rejects_invalid_queries(self):
        response = self.client_for(self.engineer).post(reverse("configurations:search"), {"type": "vlan", "q": "9999"})
        self.assertContains(response, "VLAN entre 1 et 4094")

    def test_change_journal_filters_and_totals(self):
        client = self.client_for(self.reader)
        url = reverse("configurations:changes")
        response = client.get(url, {"periode": "tout"})
        self.assertEqual(response.status_code, 200)
        totals = response.context["totals"]
        self.assertGreaterEqual(totals["changes"], totals["commits"])
        self.assertNotContains(response, "Voir les différences")
        response = client.get(url, {"periode": "tout", "equipement": self.device.pk})
        self.assertTrue(all(v.device_id == self.device.pk for v in response.context["page_obj"]))
        response = client.get(url, {"periode": "tout", "attribution": "confirmed"})
        self.assertTrue(all(v.attribution.level == "confirmed" for v in response.context["page_obj"]))
        response = client.get(url, {"periode": "tout", "hors_horaires": "detection"})
        self.assertEqual(response.status_code, 200)
        response = client.get(url, {"periode": "tout", "heure": "3"})
        from django.utils import timezone
        self.assertTrue(all(timezone.localtime(v.committed_at).hour == 3 for v in response.context["page_obj"]))

    def test_change_detail_shows_seconds_and_utc(self):
        response = self.client_for(self.reader).get(reverse("configurations:change", args=[self.latest.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Stockage UTC")
