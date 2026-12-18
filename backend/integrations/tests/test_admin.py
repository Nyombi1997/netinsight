import secrets

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase, override_settings

from core.timeutils import utcnow
from devices.models import Device, Site
from integrations.models import SyncAnomaly, SyncRun

IMPORTED_APPS = {"devices", "integrations", "configurations"}


# Le stockage à manifeste exige collectstatic : inutile pour ces tests.
@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class AdminPermissionTests(TestCase):
    def setUp(self):
        self.password = secrets.token_urlsafe(24)
        User = get_user_model()
        self.reader = User.objects.create_user("lecteur", password=self.password)
        self.staff = User.objects.create_user("staff", password=self.password, is_staff=True)
        self.viewer = User.objects.create_user("viewer", password=self.password, is_staff=True)
        self.viewer.user_permissions.add(Permission.objects.get(codename="view_device"))
        self.superuser = User.objects.create_superuser("admin", password=self.password)
        site = Site.objects.create(name="SITE-01", netbox_id=1)
        self.device = Device.objects.create(netbox_id=1, name="rtr-01", primary_ip="192.0.2.1",
                                            site=site, in_netbox=True)
        Device.objects.create(netbox_id=2, name="sw-02", in_netbox=True)
        self.url = "/admin/devices/device/"

    def test_anonymous_is_redirected(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        # LoginRequiredMiddleware redirige vers la page de connexion du portail.
        self.assertTrue(response["Location"].startswith(("/connexion/", "/admin/login/")))

    def test_non_staff_user_is_refused(self):
        self.client.force_login(self.reader)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_staff_without_permission_gets_403(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_view_permission_allows_read_only_access(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(f"{self.url}{self.device.pk}/change/").status_code, 200)
        self.assertEqual(self.client.get(f"{self.url}add/").status_code, 403)
        self.assertEqual(self.client.get("/admin/integrations/syncrun/").status_code, 403)

    def test_superuser_cannot_modify_imported_data(self):
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get(f"{self.url}add/").status_code, 403)
        response = self.client.post(f"{self.url}{self.device.pk}/change/", {"name": "pirate"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post(f"{self.url}{self.device.pk}/delete/", {"post": "yes"}).status_code, 403)
        self.device.refresh_from_db()
        self.assertEqual(self.device.name, "rtr-01")

    def test_search_and_filters(self):
        self.client.force_login(self.superuser)
        response = self.client.get(self.url, {"q": "192.0.2.1"})
        self.assertContains(response, "rtr-01")
        self.assertNotContains(response, "sw-02")
        response = self.client.get(self.url, {"status__exact": "unmonitored"})
        self.assertEqual(response.status_code, 200)
        response = self.client.get(self.url, {"q": "sw"})
        self.assertContains(response, "sw-02")

    def test_every_imported_model_is_read_only(self):
        request = RequestFactory().get("/admin/")
        request.user = self.superuser
        checked = 0
        for model, model_admin in admin.site._registry.items():
            if model._meta.app_label not in IMPORTED_APPS:
                continue
            checked += 1
            self.assertFalse(model_admin.has_add_permission(request), model)
            self.assertFalse(model_admin.has_change_permission(request), model)
            self.assertFalse(model_admin.has_delete_permission(request), model)
            self.assertTrue(model_admin.has_view_permission(request), model)
        self.assertGreaterEqual(checked, 15)

    def test_admin_pages_render_for_superuser(self):
        run = SyncRun.objects.create(started_at=utcnow(), finished_at=utcnow(), sources="netbox",
                                     status="success")
        SyncAnomaly.objects.create(fingerprint="x", kind="duplicate_name", severity="warning",
                                   stage="netbox", message="Nom en doublon", first_seen_at=utcnow(),
                                   last_seen_at=utcnow(), last_run=run)
        self.client.force_login(self.superuser)
        for model, _ in admin.site._registry.items():
            if model._meta.app_label not in IMPORTED_APPS:
                continue
            url = f"/admin/{model._meta.app_label}/{model._meta.model_name}/"
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get(f"/admin/integrations/syncrun/{run.pk}/change/").status_code, 200)
