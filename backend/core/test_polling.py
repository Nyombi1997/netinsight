from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from dashboard.views import supervision
from integrations.models import SyncRun


class PollTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="clock",is_superuser=True,is_staff=True)
        self.client.force_login(user)
        self.second = Client()
        self.second.cookies.update(self.client.cookies)
        self.session = Session.objects.get(pk=self.client.session.session_key)

    def poll(self, client, name, etag=""):
        return client.get(reverse(name), HTTP_X_NETINSIGHT_POLL="1", HTTP_IF_NONE_MATCH=etag)

    def test_idle_two_tabs(self):
        origin = self.session.expire_date - timedelta(minutes=30)
        for step in range(1, 123):
            now = origin + timedelta(seconds=step*15)
            with patch("django.utils.timezone.now", return_value=now):
                for client, name in [(self.client,"core:notifications"),(self.second,"dashboard_latest")]:
                    response = self.poll(client,name)
                    self.assertEqual(response.status_code, 200 if step < 120 else 302)
                    self.assertNotIn(settings.SESSION_COOKIE_NAME, response.cookies)
        self.assertEqual(Session.objects.get(pk=self.session.pk).expire_date,self.session.expire_date)

    def test_human_renews_other_tab(self):
        end = self.session.expire_date
        with patch("django.utils.timezone.now",return_value=end-timedelta(seconds=60)):
            self.assertEqual(self.client.post(reverse("core:activity")).status_code,204)
        with patch("django.utils.timezone.now",return_value=end+timedelta(seconds=30)):
            self.assertEqual(self.poll(self.second,"core:notifications").status_code,200)
        with patch("django.utils.timezone.now",return_value=end+timedelta(minutes=30)):
            self.assertEqual(self.poll(self.second,"core:notifications").status_code,302)

    def test_csrf_activity(self):
        client = Client(enforce_csrf_checks=True)
        client.cookies.update(self.client.cookies)
        self.assertEqual(client.post(reverse("core:activity")).status_code,403)

    def test_http_sql(self):
        with patch("django.utils.timezone.now",return_value=timezone.now()):
            for name in ("dashboard_data","dashboard_latest","capacity_poll","core:notifications",
                         "devices:list","devices:backups","audit:operators","audit:journal","configurations:changes"):
                with self.subTest(name=name):
                    with CaptureQueriesContext(connection) as first:
                        response = self.poll(self.client,name)
                    self.assertEqual(response.status_code,200)
                    self.assertNotIn(settings.SESSION_COOKIE_NAME,response.cookies)
                    with CaptureQueriesContext(connection) as second:
                        same = self.poll(self.client,name,response["ETag"])
                    self.assertEqual((same.status_code,same.content),(304,b""))
                    self.assertLessEqual(len(second),6)
                    print(f"Mesure {name} HTTP 200/304 SQL {len(first)}/{len(second)} octets {len(response.content)}/0")
            SyncRun.objects.create(started_at=timezone.now())
            self.assertEqual(self.poll(self.client,name,response["ETag"]).status_code,200)

    @override_settings(SYNC_ENABLED=True)
    def test_states(self):
        for code,text in [("ok","En direct"),("error","Données partielles"),("stale","Données obsolètes")]:
            self.assertEqual(supervision({"last_run":None,"sources":[{"status":code}]}),text)

    @override_settings(SYNC_ENABLED=True)
    def test_running(self):
        SyncRun.objects.create(started_at=timezone.now(),status="running")
        self.assertContains(self.client.get(reverse("dashboard")), "Synchronisation en cours")

    def test_standard_account(self):
        from accounts.roles import READER, set_role
        user=get_user_model().objects.create_user(username="monitor")
        set_role(user,READER)
        self.client.force_login(user)
        with patch("django.utils.timezone.now",return_value=timezone.now()):
            with CaptureQueriesContext(connection) as initial:
                response=self.poll(self.client,"dashboard_data")
            with CaptureQueriesContext(connection) as repeated:
                same=self.poll(self.client,"dashboard_data",response["ETag"])
            self.assertEqual(same.status_code,304)
            print(f"Mesure lecteur SQL {len(initial)}/{len(repeated)} octets {len(response.content)}/0")
            user.groups.clear()
            self.assertEqual(self.poll(self.client,"dashboard_data",response["ETag"]).status_code,403)
