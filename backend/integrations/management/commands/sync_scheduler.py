"""Boucle de synchronisation périodique du service config-portal-sync.

- Intervalle : SYNC_INTERVAL_MINUTES (10 minutes par défaut).
- Inactive tant que SYNC_ENABLED n'est pas vrai (aucune source contactée).
- Le verrou PostgreSQL empêche tout chevauchement, y compris avec une
  exécution manuelle de sync_network.
- Arrêt propre sur SIGTERM / SIGINT.
"""

import logging
import signal
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections, connection

from core.security import sanitize_error
from integrations.models import SyncRun
from integrations.services.runtime import connectors_for_environment
from integrations.services.sync import SyncAlreadyRunning, SyncRefused, format_report, run_sync

logger = logging.getLogger("integrations.scheduler")


class Command(BaseCommand):
    help = "Exécute la synchronisation toutes les SYNC_INTERVAL_MINUTES minutes."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Une seule itération puis arrêt.")

    def handle(self, *args, **options):
        from django.core.management import call_command

        call_command("check_portal_data")
        self.stopping = False
        signal.signal(signal.SIGTERM, self._stop)
        signal.signal(signal.SIGINT, self._stop)
        interval = max(60, settings.SYNC_INTERVAL_MINUTES * 60)
        logger.info("Planificateur démarré (intervalle %s s, activé : %s).",
                    interval, settings.SYNC_ENABLED)
        disabled_logged = False
        while not self.stopping:
            started = time.monotonic()
            if settings.SYNC_ENABLED:
                disabled_logged = False
                self.run_once()
            elif not disabled_logged:
                logger.info("Synchronisation désactivée (SYNC_ENABLED=false) : aucune source contactée.")
                disabled_logged = True
            if options["once"]:
                break
            self._sleep(interval - (time.monotonic() - started))
        logger.info("Planificateur arrêté.")

    def run_once(self):
        # Hors transaction englobante (tests), les connexions sont recyclées
        # entre deux itérations pour ne pas garder une connexion périmée.
        recycle = not connection.in_atomic_block
        if recycle:
            close_old_connections()
        try:
            report = run_sync(connectors_for_environment(), trigger=SyncRun.Trigger.SCHEDULED)
            for line in format_report(report).splitlines():
                logger.info(line)
        except SyncAlreadyRunning as exc:
            logger.info(str(exc))
        except SyncRefused as exc:
            logger.error("Synchronisation refusée : %s", sanitize_error(exc))
        except Exception as exc:  # la boucle ne doit jamais s'arrêter sur une erreur
            logger.error("Synchronisation en échec : %s", sanitize_error(exc))
        finally:
            if recycle:
                connection.close()

    def _sleep(self, seconds):
        deadline = time.monotonic() + max(0, seconds)
        while not self.stopping and time.monotonic() < deadline:
            time.sleep(min(1.0, deadline - time.monotonic()))

    def _stop(self, signum, frame):
        self.stopping = True
