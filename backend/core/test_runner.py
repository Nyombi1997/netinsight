"""Exécuteur de tests : stockage statique simple (sans collectstatic)."""

from django.conf import settings
from django.test.runner import DiscoverRunner


class PortalTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        settings.STORAGES = {
            **settings.STORAGES,
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        }
