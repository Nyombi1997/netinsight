"""Base de test commune : portail alimenté par le jeu de démonstration.

Chaque classe de test crée le dépôt Git de démonstration dans un dossier
temporaire, le synchronise par le moteur réel (seed_demo), puis crée un
compte par profil. Aucun service externe n'est contacté.
"""

import os
import shutil
import tempfile
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from accounts.roles import ADMIN, ENGINEER, READER, set_role

PASSWORD = "Test-Portail-2026!"


class DemoPortalTestCase(TestCase):
    seed_activity = True

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.mkdtemp(prefix="ni-test-")
        cls.demo_path = os.path.join(cls._tmp, "demo", "configs.git")
        cls._settings = override_settings(
            APP_ENV="development", DEMO_MODE=True, NETBOX_URL="", NETBOX_TOKEN="", OXIDIZED_URL="",
            OXIDIZED_GIT_PATH="", DEMO_GIT_PATH=cls.demo_path, CONFIG_READER_MODE="local",
            CONFIG_READER_GIT_PATH="", CONFIG_READER_URL="", CONFIG_READER_TOKEN="")
        cls._settings.enable()
        try:
            super().setUpClass()
        except Exception:
            cls._settings.disable()
            shutil.rmtree(cls._tmp, True)
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            super().tearDownClass()
        finally:
            cls._settings.disable()
            shutil.rmtree(cls._tmp, True)

    @classmethod
    def setUpTestData(cls):
        args = [] if cls.seed_activity else ["--no-activity"]
        call_command("seed_demo", *args, stdout=StringIO())
        # Statistiques réalistes pour le planificateur (sinon tables vues vides).
        from integrations.services.sync import refresh_statistics
        refresh_statistics()
        cls.reader = cls.make_user("t-lecteur", READER)
        cls.engineer = cls.make_user("t-ingenieur", ENGINEER)
        cls.engineer2 = cls.make_user("t-ingenieur2", ENGINEER)
        cls.admin = cls.make_user("t-admin", ADMIN)
        cls.nobody = cls.make_user("t-sans-profil", None)

    @classmethod
    def make_user(cls, username, role):
        user = get_user_model().objects.create_user(username=username, password=PASSWORD)
        if role:
            set_role(user, role)
        return user

    def client_for(self, user):
        self.client.force_login(user)
        return self.client
