"""Synchronisation NetBox / Oxidized / Git.

Exemples :
    python manage.py sync_network
    python manage.py sync_network --dry-run
    python manage.py sync_network --source netbox --source oxidized
    python manage.py sync_network --source git --full
"""

from django.core.management.base import BaseCommand, CommandError

from integrations.models import SyncRun
from integrations.services.runtime import connectors_for_environment
from integrations.services.sync import (
    SOURCES,
    SyncAlreadyRunning,
    SyncRefused,
    format_report,
    run_sync,
)

EXIT_PARTIAL = 1
EXIT_LOCKED = 3


class Command(BaseCommand):
    help = "Synchronise les équipements depuis NetBox, Oxidized et Git (lecture seule des sources)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true",
            help="Exécuter et afficher le rapport sans aucune écriture persistante.",
        )
        parser.add_argument(
            "--source", action="append", choices=[str(s) for s in SOURCES], dest="sources",
            help="Source à synchroniser (répétable). Défaut : toutes.",
        )
        parser.add_argument(
            "--full", action="store_true",
            help="Réimport complet de l'historique Git (sans doublon).",
        )

    def handle(self, *args, **options):
        try:
            connectors = connectors_for_environment()
            report = run_sync(
                connectors, sources=options["sources"], full=options["full"],
                dry_run=options["dry_run"], trigger=SyncRun.Trigger.MANUAL,
            )
        except SyncAlreadyRunning as exc:
            raise CommandError(str(exc), returncode=EXIT_LOCKED) from None
        except SyncRefused as exc:
            raise CommandError(str(exc)) from None

        self.stdout.write(format_report(report))
        if report.status != SyncRun.Status.SUCCESS:
            raise CommandError(
                "Synchronisation incomplète : voir les erreurs ci-dessus.",
                returncode=EXIT_PARTIAL,
            )
