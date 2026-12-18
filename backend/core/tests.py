import logging
import os
from datetime import datetime, timezone
from unittest import mock

import psycopg
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from core.environment import demo_refusal_reason
from core.locks import LockNotAcquired, advisory_lock, lock_key
from core.security import RedactSecretsFilter, redact, sanitize_error
from core.timeutils import from_timestamp, parse_datetime_utc


class TimeParsingTests(SimpleTestCase):
    def test_oxidized_format(self):
        self.assertEqual(parse_datetime_utc("2026-12-18 12:58:34 UTC"),
                         datetime(2026, 12, 18, 12, 58, 34, tzinfo=timezone.utc))

    def test_iso_formats_are_converted_to_utc(self):
        self.assertEqual(parse_datetime_utc("2026-12-18T13:58:34+01:00"),
                         datetime(2026, 12, 18, 12, 58, 34, tzinfo=timezone.utc))
        self.assertEqual(parse_datetime_utc("2026-12-18T12:58:34.5Z").microsecond, 500000)
        self.assertEqual(parse_datetime_utc("2026-12-18 12:58:34").tzinfo, timezone.utc)

    def test_unknown_and_invalid_values(self):
        for value in (None, "", "unknown", "never", "pas une date", {}, [], True):
            self.assertIsNone(parse_datetime_utc(value), value)

    def test_timestamps(self):
        self.assertEqual(from_timestamp("1766062714"),
                         datetime(2025, 12, 18, 12, 58, 34, tzinfo=timezone.utc))
        self.assertIsNone(from_timestamp("x"))
        self.assertEqual(parse_datetime_utc(0), datetime(1970, 1, 1, tzinfo=timezone.utc))


class SecretRedactionTests(SimpleTestCase):
    def test_common_patterns_are_masked(self):
        samples = {
            "Authorization: Bearer nbt_abc.def123456": "nbt_abc",
            "token abcdef0123456789": "abcdef0123456789",
            "http://admin:motdepasse@netbox.invalid/api": "motdepasse",
            "password=Sup3rSecret&x=1": "Sup3rSecret",
            '{"secret": "valeur-cachee"}': "valeur-cachee",
            "snmp community=public123": "public123",
        }
        for text, secret in samples.items():
            self.assertNotIn(secret, redact(text), text)

    @mock.patch.dict(os.environ, {"NETBOX_TOKEN": "jeton-configure-tres-long"})
    def test_configured_secret_values_are_masked(self):
        self.assertNotIn("jeton-configure-tres-long", sanitize_error("échec avec jeton-configure-tres-long"))

    def test_messages_are_truncated_and_single_line(self):
        message = sanitize_error("a\nb\t" + "x" * 1000)
        self.assertNotIn("\n", message)
        self.assertLessEqual(len(message), 500)

    def test_log_filter(self):
        record = logging.LogRecord("integrations", logging.ERROR, __file__, 1,
                                   "Erreur %s", ("Authorization: Bearer nbt_secret_123456",), None)
        RedactSecretsFilter().filter(record)
        self.assertNotIn("nbt_secret_123456", record.getMessage())


class AdvisoryLockTests(TestCase):
    def test_lock_is_exclusive_between_connections(self):
        settings = connection.settings_dict
        with psycopg.connect(dbname=settings["NAME"], user=settings["USER"],
                             password=settings["PASSWORD"], host=settings["HOST"],
                             port=settings["PORT"], autocommit=True) as other:
            other.execute("SELECT pg_advisory_lock(%s)", [lock_key("essai")])
            with self.assertRaises(LockNotAcquired):
                with advisory_lock("essai"):
                    pass
            other.execute("SELECT pg_advisory_unlock(%s)", [lock_key("essai")])
        with advisory_lock("essai"):
            pass


class EnvironmentGuardTests(SimpleTestCase):
    @override_settings(APP_ENV="production", DEMO_MODE=True)
    def test_production_refuses_demo(self):
        self.assertIn("production", demo_refusal_reason())

    @override_settings(APP_ENV="development", DEMO_MODE=True, NETBOX_URL="", OXIDIZED_URL="",
                       OXIDIZED_GIT_PATH="/data/oxidized/configs.git")
    def test_real_git_path_refuses_demo(self):
        self.assertIn("OXIDIZED_GIT_PATH", demo_refusal_reason())

    @override_settings(APP_ENV="development", DEMO_MODE=True, NETBOX_URL="", OXIDIZED_URL="",
                       OXIDIZED_GIT_PATH="")
    def test_development_allows_demo(self):
        self.assertIsNone(demo_refusal_reason())
