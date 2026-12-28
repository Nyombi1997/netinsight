"""Boucle de synchronisation périodique du service config-portal-sync.

- Échéances monotones indépendantes et regroupement des sources échues.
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
from integrations.models import Source, SyncRun
from integrations.services.runtime import connectors_for_environment
from integrations.services.sync import SyncAlreadyRunning, SyncRefused, format_report, run_sync

logger = logging.getLogger("integrations.scheduler")


def intervals():
    return {source: getattr(settings, f"{source.upper()}_SYNC_INTERVAL_SECONDS")
            for source in (Source.NETBOX, Source.OXIDIZED, Source.GIT)}


class Schedule:
    def __init__(self, periods):
        self.periods = periods
        self.due = dict.fromkeys(periods, 0)

    def tick(self, now, execute):
        sources = [key for key, deadline in self.due.items() if deadline <= now]
        if sources:
            done = execute(sources)
            for source in sources:
                period = self.periods[source]
                self.due[source] = now + (period if done else min(10, period))
        return min(self.due.values())


class Command(BaseCommand):
    help = "Synchronise chaque source à son échéance."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Une seule itération puis arrêt.")

    def handle(self, *args, **options):
        from django.core.management import call_command

        call_command("check_portal_data")
        self.stopping = False
        signal.signal(signal.SIGTERM, self._stop)
        signal.signal(signal.SIGINT, self._stop)
        schedule = Schedule(intervals())
        logger.info("Planificateur démarré, secondes par source %s", schedule.periods)
        disabled_logged = False
        while not self.stopping:
            started = time.monotonic()
            deadline = started + 60
            if settings.SYNC_ENABLED:
                disabled_logged = False
                deadline = schedule.tick(started, self.run_once)
            elif not disabled_logged:
                logger.info("Synchronisation désactivée (SYNC_ENABLED=false) : aucune source contactée.")
                disabled_logged = True
            if options["once"]:
                break
            self._sleep(max(1, deadline - time.monotonic()))
        logger.info("Planificateur arrêté.")

    def run_once(self, sources):
        # Hors transaction englobante (tests), les connexions sont recyclées
        # entre deux itérations pour ne pas garder une connexion périmée.
        recycle = not connection.in_atomic_block
        if recycle:
            close_old_connections()
        try:
            report = run_sync(connectors_for_environment(), sources=sources, full=False, trigger=SyncRun.Trigger.SCHEDULED)
            for line in format_report(report).splitlines():
                logger.info(line)
            return True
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
            time.sleep(max(0, min(1.0, deadline - time.monotonic())))

    def _stop(self, signum, frame):
        self.stopping = True
