"""Ressources statiques : locales, complètes et compatibles avec le stockage de production."""

import os
import re
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings

from core.assets import asset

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
            for item in ("css/app.css", "css/admin.css", "js/app.js", "js/storage-cleanup.js", "img/icons.svg"):
                self.assertRegex(asset(item), r"\.[a-f0-9]{12}\.\w+\?v=\d+$")
            response = self.client.get(asset("css/app.css"), HTTP_ACCEPT_ENCODING="gzip")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers.get("Content-Encoding"), "gzip")
            self.assertIn("immutable", response.headers["Cache-Control"])
            response.close()
        self.assertTrue((Path(target) / "staticfiles.json").exists())

    def test_light_only(self):
        for template in ("accounts/lockout.html", "403.html", "404.html", "500.html", "admin/base_site.html"):
            with self.subTest(template=template):
                html = render_to_string(template)
                self.assertIn('<meta name="color-scheme" content="only light">', html)
                self.assertIn("storage-cleanup", html)
                self.assertNotRegex(html, r"theme-toggle|dark_mode|js/theme")
        for name in ("css/app.css", "css/admin.css", "js/charts.js", "js/app.js"):
            content = (STATIC / name).read_text()
            self.assertNotRegex(content, r"prefers-color-scheme|ni:theme|[.]dark\b|dark\\:")
            if name.endswith(".css"):
                self.assertRegex(content, r"color-scheme:\s*(?:only light|light only)")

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


class AssetTests(SimpleTestCase):
    def test_development_versions(self):
        with tempfile.TemporaryDirectory() as directory, override_settings(DEBUG=True, STATICFILES_DIRS=[directory]):
            path = Path(directory) / "sample.js"
            path.write_text("x")
            first = asset("sample.js?mode=1#test")
            self.assertRegex(first, r"mode=1&v=\d+#test$")
            self.assertEqual(first, asset("sample.js?mode=1#test"))
            path.write_text("xx")
            os.utime(path, (100, 100))
            self.assertNotEqual(first, asset("sample.js?mode=1#test"))
            self.assertEqual(asset("unknown.svg"), "/static/unknown.svg")
            os.utime(path, (0, 0))
            fallback = asset("sample.js")
            self.assertEqual(fallback, asset("sample.js"))
            path.write_text("yyy")
            os.utime(path, (0, 0))
            self.assertNotEqual(fallback, asset("sample.js"))
