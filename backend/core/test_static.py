"""Ressources statiques : locales, complètes et compatibles avec le stockage de production."""

import re
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

STATIC = Path(settings.BASE_DIR) / "static"


class StaticAssetsTests(SimpleTestCase):
    def test_production_collectstatic_succeeds(self):
        """Le stockage manifeste (Whitenoise) échoue sur toute référence manquante."""
        target = tempfile.mkdtemp(prefix="ni-static-")
        self.addCleanup(shutil.rmtree, target, True)
        storages = {**settings.STORAGES, "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}}
        with override_settings(STATIC_ROOT=target, STORAGES=storages):
            call_command("collectstatic", "--noinput", verbosity=0, stdout=StringIO())
        self.assertTrue((Path(target) / "staticfiles.json").exists())

    def test_no_external_resources(self):
        templates = Path(settings.BASE_DIR) / "templates"
        pattern = re.compile(r'(?:src|href)="(?:https?:)?//', re.I)
        for path in list(templates.rglob("*.html")) + [STATIC / "css" / "app.css"]:
            self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")), path)
        self.assertNotIn("@import url(http", (STATIC / "css" / "app.css").read_text(encoding="utf-8"))

    def test_icons_used_in_templates_exist_in_sprite(self):
        sprite = (STATIC / "img" / "icons.svg").read_text(encoding="utf-8")
        available = set(re.findall(r'<symbol id="([a-z0-9-]+)"', sprite))
        used = set()
        for path in (Path(settings.BASE_DIR) / "templates").rglob("*.html"):
            used |= set(re.findall(r'\{% icon "([a-z0-9-]+)"', path.read_text(encoding="utf-8")))
        self.assertTrue(used)
        self.assertEqual(used - available, set())
