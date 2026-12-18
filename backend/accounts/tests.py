"""Tests de l'authentification du portail.

Couvre : accès anonymes, connexion, déconnexion, protection CSRF,
paramètres de session et verrouillage après cinq échecs (django-axes).
"""

import secrets

from axes.models import AccessAttempt
from axes.utils import reset as axes_reset
from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import Client, TestCase
from django.urls import reverse

LOGIN_URL = "/connexion/"
LOGOUT_URL = "/deconnexion/"
DASHBOARD_URL = "/"


def make_password():
    """Mot de passe aléatoire généré à l'exécution (aucun secret codé en dur)."""
    return secrets.token_urlsafe(24)


class AuthTestMixin:
    username = "ingenieur.test"

    def setUp(self):
        super().setUp()
        self.password = make_password()
        self.user = get_user_model().objects.create_user(
            username=self.username,
            password=self.password,
        )

    def tearDown(self):
        axes_reset()
        super().tearDown()

    def post_login(self, username=None, password=None, client=None, **extra):
        data = {
            "username": username if username is not None else self.username,
            "password": password if password is not None else self.password,
        }
        data.update(extra)
        return (client or self.client).post(LOGIN_URL, data)

    def assert_authenticated(self, client=None):
        self.assertIn(SESSION_KEY, (client or self.client).session)

    def assert_anonymous(self, client=None):
        self.assertNotIn(SESSION_KEY, (client or self.client).session)


class UrlConfigurationTests(TestCase):
    def test_urls_are_french(self):
        self.assertEqual(reverse("login"), LOGIN_URL)
        self.assertEqual(reverse("logout"), LOGOUT_URL)
        self.assertEqual(reverse("dashboard"), DASHBOARD_URL)
        self.assertEqual(settings.LOGIN_URL, LOGIN_URL)


class AnonymousAccessTests(TestCase):
    def test_dashboard_redirects_anonymous_user_to_login(self):
        response = self.client.get(DASHBOARD_URL)
        self.assertRedirects(
            response,
            f"{LOGIN_URL}?next=/",
            fetch_redirect_response=False,
        )

    def test_admin_redirects_anonymous_user_to_admin_login(self):
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/admin/login/"))

    def test_unknown_page_returns_404_for_anonymous_user(self):
        # LoginRequiredMiddleware ne protège que les URL résolues :
        # une URL inexistante renvoie 404 sans exposer de contenu.
        response = self.client.get("/page-inexistante/")
        self.assertEqual(response.status_code, 404)

    def test_login_page_is_public(self):
        response = self.client.get(LOGIN_URL)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, 'lang="fr"')
        self.assertTemplateUsed(response, "accounts/login.html")


class LoginTests(AuthTestMixin, TestCase):
    def test_valid_credentials_log_user_in(self):
        response = self.post_login()
        self.assertRedirects(
            response, DASHBOARD_URL, fetch_redirect_response=False
        )
        self.assert_authenticated()

    def test_authenticated_user_can_access_dashboard(self):
        self.post_login()
        response = self.client.get(DASHBOARD_URL)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.username)

    def test_wrong_password_is_rejected(self):
        response = self.post_login(password="mauvais-" + make_password())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Identifiant ou mot de passe incorrect")
        self.assert_anonymous()

    def test_unknown_user_is_rejected(self):
        response = self.post_login(username="inconnu")
        self.assertEqual(response.status_code, 200)
        self.assert_anonymous()

    def test_inactive_user_is_rejected(self):
        self.user.is_active = False
        self.user.save()
        response = self.post_login()
        self.assertEqual(response.status_code, 200)
        self.assert_anonymous()

    def test_error_message_does_not_reveal_password(self):
        wrong = "mauvais-" + make_password()
        response = self.post_login(password=wrong)
        self.assertNotContains(response, wrong)

    def test_safe_next_parameter_is_followed(self):
        response = self.post_login(next="/admin/")
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)

    def test_external_next_parameter_is_ignored(self):
        response = self.post_login(next="https://exemple.invalid/")
        self.assertRedirects(
            response, DASHBOARD_URL, fetch_redirect_response=False
        )

    def test_authenticated_user_is_redirected_from_login_page(self):
        self.post_login()
        response = self.client.get(LOGIN_URL)
        self.assertRedirects(
            response, DASHBOARD_URL, fetch_redirect_response=False
        )


class CsrfTests(AuthTestMixin, TestCase):
    def test_login_without_csrf_token_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        response = self.post_login(client=client)
        self.assertEqual(response.status_code, 403)
        self.assert_anonymous(client)

    def test_logout_without_csrf_token_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(LOGOUT_URL)
        self.assertEqual(response.status_code, 403)
        self.assert_authenticated(client)


class LogoutTests(AuthTestMixin, TestCase):
    def test_logout_ends_session_and_redirects_to_login(self):
        self.post_login()
        response = self.client.post(LOGOUT_URL)
        self.assertRedirects(response, LOGIN_URL, fetch_redirect_response=False)
        self.assert_anonymous()

        response = self.client.get(DASHBOARD_URL)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(LOGIN_URL))

    def test_logout_with_get_is_not_allowed(self):
        self.post_login()
        response = self.client.get(LOGOUT_URL)
        self.assertEqual(response.status_code, 405)
        self.assert_authenticated()


class SessionSettingsTests(TestCase):
    def test_session_expires_after_30_minutes_of_inactivity(self):
        self.assertEqual(settings.SESSION_COOKIE_AGE, 30 * 60)
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)

    def test_cookies_are_protected(self):
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Lax")
        self.assertIn(
            "django.middleware.csrf.CsrfViewMiddleware", settings.MIDDLEWARE
        )


class LockoutTests(AuthTestMixin, TestCase):
    failure_limit = 5

    def fail(self, count, username=None):
        responses = []
        for _ in range(count):
            responses.append(
                self.post_login(
                    username=username, password="mauvais-" + make_password()
                )
            )
        return responses

    def test_limit_is_five_attempts(self):
        self.assertEqual(settings.AXES_FAILURE_LIMIT, self.failure_limit)

    def test_four_failures_do_not_lock_the_account(self):
        responses = self.fail(self.failure_limit - 1)
        self.assertTrue(all(r.status_code == 200 for r in responses))

        response = self.post_login()
        self.assertRedirects(
            response, DASHBOARD_URL, fetch_redirect_response=False
        )
        self.assert_authenticated()

    def test_fifth_failure_locks_the_account(self):
        responses = self.fail(self.failure_limit)
        self.assertTrue(all(r.status_code == 200 for r in responses[:-1]))
        self.assertEqual(responses[-1].status_code, 429)
        self.assertContains(responses[-1], "Compte verrouillé", status_code=429)
        self.assertTrue(
            AccessAttempt.objects.filter(username=self.username).exists()
        )

    def test_locked_account_refuses_correct_password(self):
        self.fail(self.failure_limit)
        response = self.post_login()
        self.assertEqual(response.status_code, 429)
        self.assert_anonymous()

    def test_lockout_is_per_username(self):
        other_password = make_password()
        get_user_model().objects.create_user(
            username="autre.utilisateur", password=other_password
        )
        self.fail(self.failure_limit)

        response = self.post_login(
            username="autre.utilisateur", password=other_password
        )
        self.assertRedirects(
            response, DASHBOARD_URL, fetch_redirect_response=False
        )

    def test_successful_login_resets_failure_counter(self):
        self.fail(self.failure_limit - 1)
        self.post_login()
        self.client.post(LOGOUT_URL)

        responses = self.fail(self.failure_limit - 1)
        self.assertTrue(all(r.status_code == 200 for r in responses))

    def test_unlock_by_administrator_reset(self):
        self.fail(self.failure_limit)
        axes_reset(username=self.username)

        response = self.post_login()
        self.assertRedirects(
            response, DASHBOARD_URL, fetch_redirect_response=False
        )
