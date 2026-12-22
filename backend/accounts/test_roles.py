"""Tests : profils, permissions, administration des comptes et journal des connexions."""

from io import StringIO

from axes.utils import reset as axes_reset
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from audit.models import AuditEvent

from .roles import ADMIN, ENGINEER, READER, ROLES, ensure_roles, role_of, set_role

User = get_user_model()
PASSWORD = "Role-Test-2026!x"


def user_with(username, role=None, **extra):
    user = User.objects.create_user(username=username, password=PASSWORD, **extra)
    if role:
        set_role(user, role)
    return user


class RoleDefinitionTests(TestCase):
    def test_groups_exist_after_migrations(self):
        self.assertEqual(set(Group.objects.filter(name__in=ROLES).values_list("name", flat=True)), set(ROLES))

    def test_init_roles_is_idempotent(self):
        out = StringIO()
        call_command("init_roles", stdout=out)
        counts = {g.name: g.permissions.count() for g in Group.objects.filter(name__in=ROLES)}
        call_command("init_roles", stdout=StringIO())
        self.assertEqual(counts, {g.name: g.permissions.count() for g in Group.objects.filter(name__in=ROLES)})
        self.assertEqual(Group.objects.filter(name__in=ROLES).count(), 3)

    def test_superuser_is_left_untouched(self):
        root = User.objects.create_superuser("racine", password=PASSWORD)
        call_command("init_roles", stdout=StringIO())
        root.refresh_from_db()
        self.assertTrue(root.is_superuser)
        self.assertFalse(root.groups.exists())
        self.assertEqual(role_of(root), ADMIN)

    def test_permission_matrix(self):
        report, missing = ensure_roles(strict=False)
        self.assertEqual(list(missing), [])
        reader, engineer, admin = user_with("l", READER), user_with("i", ENGINEER), user_with("a", ADMIN)
        matrix = {
            "devices.view_device": (True, True, True),
            "configurations.view_config_content": (False, True, True),
            "configurations.compare_versions": (False, True, True),
            "configurations.search_config": (False, True, True),
            "devices.export_devices": (False, True, True),
            "audit.justify_change": (False, True, True),
            "audit.validate_change": (False, False, True),
            "audit.view_auditevent": (False, False, True),
            "accounts.manage_users": (False, False, True),
        }
        for perm, expected in matrix.items():
            got = tuple(User.objects.get(pk=u.pk).has_perm(perm) for u in (reader, engineer, admin))
            self.assertEqual(got, expected, perm)

    def test_set_role_replaces_previous_role(self):
        user = user_with("multi", READER)
        set_role(user, ENGINEER)
        self.assertEqual(list(user.groups.values_list("name", flat=True)), [ENGINEER])


class UserAdministrationTests(TestCase):
    def setUp(self):
        self.admin = user_with("chef", ADMIN)
        self.engineer = user_with("ing", ENGINEER)
        self.client.force_login(self.admin)

    def test_non_admin_cannot_manage_users(self):
        self.client.force_login(self.engineer)
        for url in (reverse("accounts:users"), reverse("accounts:user_add"),
                    reverse("accounts:user_edit", args=[self.admin.pk]), reverse("audit:journal"),
                    reverse("audit:connections"), reverse("core:settings")):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_create_user_with_role_is_audited(self):
        response = self.client.post(reverse("accounts:user_add"), {
            "username": "nouveau", "first_name": "N", "last_name": "U", "email": "", "is_active": "on",
            "role": READER, "job_title": "NOC", "password1": "Nouveau-Compte-2026!", "password2": "Nouveau-Compte-2026!"})
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="nouveau")
        self.assertEqual(role_of(user), READER)
        event = AuditEvent.objects.get(action="user_create")
        self.assertNotIn("Nouveau-Compte-2026!", str(event.details) + event.message)

    def test_role_change_is_logged_as_permission_change(self):
        self.client.post(reverse("accounts:user_edit", args=[self.engineer.pk]), {
            "first_name": "", "last_name": "", "email": "", "is_active": "on", "role": ADMIN, "job_title": ""})
        self.assertEqual(role_of(User.objects.get(pk=self.engineer.pk)), ADMIN)
        self.assertTrue(AuditEvent.objects.filter(action="permission_change", object_repr="ing").exists())

    def test_admin_cannot_deactivate_or_demote_self(self):
        response = self.client.post(reverse("accounts:user_edit", args=[self.admin.pk]), {
            "first_name": "", "last_name": "", "email": "", "role": READER, "job_title": ""})
        self.assertEqual(response.status_code, 200)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(role_of(User.objects.get(pk=self.admin.pk)), ADMIN)

    def test_portal_admin_cannot_edit_superuser(self):
        root = User.objects.create_superuser("racine", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("accounts:user_edit", args=[root.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:user_password", args=[root.pk])).status_code, 403)

    def test_password_reset_is_audited_without_password(self):
        self.client.post(reverse("accounts:user_password", args=[self.engineer.pk]),
                         {"password1": "Autre-Secret-2026!", "password2": "Autre-Secret-2026!"})
        self.engineer.refresh_from_db()
        self.assertTrue(self.engineer.check_password("Autre-Secret-2026!"))
        event = AuditEvent.objects.get(action="password_reset")
        self.assertNotIn("Autre-Secret", str(event.details) + event.message)


class ConnectionLoggingTests(TestCase):
    def setUp(self):
        axes_reset()
        self.user = user_with("agent", READER)

    def tearDown(self):
        axes_reset()

    def login(self, username, password):
        return self.client.post(reverse("login"), {"username": username, "password": password},
                                REMOTE_ADDR="192.0.2.10")

    def test_success_failure_and_logout_are_logged(self):
        self.login("agent", "mauvais-mot-de-passe")
        self.login("agent", PASSWORD)
        self.client.post(reverse("logout"))
        actions = list(AuditEvent.objects.order_by("occurred_at", "id").values_list("action", flat=True))
        self.assertEqual(actions, ["login_failure", "login_success", "logout"])
        success = AuditEvent.objects.get(action="login_success")
        self.assertEqual((success.username, success.role, success.ip_address), ("agent", READER, "192.0.2.10"))
        for event in AuditEvent.objects.all():
            self.assertNotIn("mauvais-mot-de-passe", str(event.details) + event.message)
            self.assertNotIn(PASSWORD, str(event.details) + event.message)

    def test_unknown_usernames_are_not_stored_in_clear(self):
        self.login("mot-de-passe-colle-par-erreur", "x")
        event = AuditEvent.objects.get(action="login_failure")
        self.assertNotIn("mot-de-passe-colle-par-erreur", event.username)
        self.assertIn("inconnu", event.username)

    def test_lockout_is_logged(self):
        for _ in range(5):
            self.login("agent", "faux")
        self.assertTrue(AuditEvent.objects.filter(action="lockout", username="agent").exists())

    def test_forwarded_header_is_ignored_without_trusted_proxy(self):
        self.client.post(reverse("login"), {"username": "agent", "password": PASSWORD},
                         REMOTE_ADDR="192.0.2.10", HTTP_X_FORWARDED_FOR="203.0.113.66")
        self.assertEqual(AuditEvent.objects.get(action="login_success").ip_address, "192.0.2.10")
