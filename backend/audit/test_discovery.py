from datetime import datetime, timezone
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.timezone import localtime

from accounts.roles import ADMIN, ENGINEER, READER, set_role
from configurations.models import ConfigFile, ConfigVersion, GitCommit
from devices.models import Device, Region, Site
from integrations.tests.helpers import WorkRepo

from .discovery import analyse
from .headers import junos
from .models import ChangeAttribution, CommitObservation, DeviceAccessEvent, Operator


@override_settings(DEMO_MODE=False, CONFIG_READER_MODE="local")
class DiscoveryTests(TestCase):
    def setUp(self):
        self.repo = WorkRepo()
        self.addCleanup(self.repo.cleanup)
        override = override_settings(OXIDIZED_GIT_PATH=self.repo.path, CONFIG_READER_GIT_PATH=self.repo.path)
        override.enable()
        self.addCleanup(override.disable)
        self.device = Device.objects.create(name="LAB-SWR01", netbox_id=1, platform="Junos",
            site=Site.objects.create(name="Site pilote", region=Region.objects.create(name="Sud")))
        self.file = ConfigFile.objects.create(path=self.device.name)
        self.previous = None

    def version(self, minute, account="lea.mbuyi@example.org", suffix="user elias {"):
        line = f"## Last commit: 2026-12-21 11:{minute}:00 UTC by {account}"
        self.repo.write(self.file.path, [line, suffix, "password hiddenTestValue"])
        when = datetime(2026, 12, 21, 11, int(minute) + 1, tzinfo=timezone.utc)
        commit = GitCommit.objects.create(hash=self.repo.commit(when=when), committed_at=when)
        self.previous = ConfigVersion.objects.create(config_file=self.file, device=self.device,
            previous_version=self.previous, commit=commit, committed_at=when, change_type="modified",
            lines_added=1, lines_removed=1)
        return self.previous

    def run_command(self, *args):
        out = StringIO()
        call_command("backfill_attributions", *args, stdout=out)
        self.assertNotIn("hiddenTestValue", out.getvalue())
        return out.getvalue()

    def test_parser(self):
        line = b"## Last commit: 2026-12-21 11:50:58 UTC by yedidia.hyongo@liquid.tech"
        parsed = junos(line)
        self.assertEqual(parsed.username, "yedidia.hyongo@liquid.tech")
        self.assertEqual(localtime(parsed.at).strftime("%H:%M:%S"), "12:50:58")
        with patch.dict("os.environ", {"NETBOX_TOKEN": parsed.username}), self.assertRaises(ValueError):
            junos(line)
        for start in [b"banner\n", b"user elias {\n", b"description ", b"  "]:
            self.assertIsNone(junos(start + line))
        for wrong in (line + b" bad", line.replace(b"UTC", b"PST"), line.replace(b"11:", b"99:")):
            with self.assertRaises(ValueError):
                junos(wrong)

    def test_replay(self):
        self.version("10")
        self.version("15")
        unchanged = self.version("15", suffix="description test")
        self.version("22", "sam")
        shared = self.version("25", "oxidized")
        self.run_command("--dry-run")
        self.assertFalse(CommitObservation.objects.exists())
        self.assertFalse(Operator.objects.exists())
        self.run_command("--device", "elsewhere")
        self.assertFalse(ChangeAttribution.objects.exists())
        self.run_command("--device", self.device.name)
        self.run_command()
        self.assertEqual(Operator.objects.count(), 2)
        self.assertEqual(ChangeAttribution.objects.count(), 4)
        self.assertEqual(unchanged.observation.state, "unchanged")
        self.assertIsNone(shared.attribution.operator_id)
        self.assertFalse(DeviceAccessEvent.objects.exists())
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(analyse(incremental=True)["versions"], 0)
        for model in (CommitObservation, ChangeAttribution, Operator):
            self.assertNotIn("hiddenTestValue", str(list(model.objects.values())))

    def test_conflict(self):
        for minute, method in [("10", "manual"), ("15", "automatic")]:
            ChangeAttribution.objects.create(version=self.version(minute), method=method, account_name="other",
                level="confirmed" if method == "manual" else "correlated", source_kind="radius")
        self.assertEqual(analyse()["conflicts"], 2)
        self.assertTrue(ChangeAttribution.objects.filter(method="manual", level="confirmed").exists())
        self.assertTrue(ChangeAttribution.objects.filter(level="conflict").exists())

    def test_views(self):
        self.version("10")
        last = self.version("20")
        analyse()
        operator = Operator.objects.get()
        detail = reverse("audit:operator_detail", args=[operator.pk]) + "?periode=tout"
        journal = reverse("configurations:changes") + "?source=junos&attribution=equipment&periode=tout"
        compare = reverse("devices:tab", args=[self.device.pk, "comparaison"]) + f"?a={last.pk}"
        for role in (READER, ADMIN, ENGINEER):
            user = get_user_model().objects.create_user(username=role)
            set_role(user, role)
            self.client.force_login(user)
            response = self.client.get(journal)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(response.context["totals"]["changes"], 2)
            if role == READER:
                self.assertNotContains(response, "lea.mbuyi")
                for url in [detail, compare, journal + "&export=csv", journal + "&intervenant=1"]:
                    self.assertEqual(self.client.get(url).status_code, 403)
                continue
            self.assertContains(response, "Lea Mbuyi")
            export = self.client.get(journal + "&export=csv")
            self.assertContains(export, "Dernier commit Junos")
            self.assertNotContains(export, "lea.mbuyi")
            self.assertNotContains(export, "hiddenTestValue")
            profile = self.client.get(detail)
            self.assertEqual(profile.context["observed"]["total"], 2)
            comparison = self.client.get(compare)
            self.assertContains(comparison, "Métadonnée seule")
            self.assertContains(comparison, "Métadonnée Junos")
            self.assertNotContains(comparison, "hiddenTestValue")

    def test_missing_invalid_clock_and_rename(self):
        old = self.version("10")
        self.file = ConfigFile.objects.create(path="renamed", renamed_from=self.file)
        renamed = self.version("10", suffix="description new")
        renamed.previous_path = old.config_file.path
        renamed.save()
        invalid = self.version("14", "bad account")
        future = self.version("16")
        future.committed_at = old.committed_at
        future.save()
        with self.assertNoLogs("audit.discovery"):
            result = analyse()
        self.assertEqual(result["errors"], 1)
        self.assertFalse(hasattr(invalid, "attribution"))
        self.assertEqual(renamed.observation.state, "unchanged")
        self.assertEqual(future.observation.state, "clock")
        self.assertEqual(future.attribution.level, "to_verify")


@override_settings(DEMO_MODE=False)
class SyncHeadersTests(TestCase):
    def test_incremental(self):
        from integrations.services.sync import run_sync
        from integrations.tests.helpers import FakeSources, nb_device, ox_node

        repo = WorkRepo()
        self.addCleanup(repo.cleanup)
        name, ip = "lab-01", "192.0.2.1"
        sources = FakeSources(devices=[nb_device(1, name, ip)], nodes=[ox_node(name, ip, model="junos")])
        with override_settings(OXIDIZED_GIT_PATH=repo.path):
            repo.write(name, ["banner", "## Last commit: 2026-12-21 11:10:00 UTC by impostor"])
            repo.commit(when=datetime(2026, 12, 21, 11, 11, tzinfo=timezone.utc))
            run_sync(sources.connectors(repo.path))
            self.assertEqual(CommitObservation.objects.get().state, "absent")
            repo.write(name, ["## Last commit: 2026-12-21 11:15:00 UTC by lea"])
            repo.commit(when=datetime(2026, 12, 21, 11, 16, tzinfo=timezone.utc))
            run_sync(sources.connectors(repo.path))
            run_sync(sources.connectors(repo.path))
            self.assertEqual(ChangeAttribution.objects.get().account_name, "lea")
