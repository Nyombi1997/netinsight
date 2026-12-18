"""Données de démonstration locales, fictives et reproductibles.

Refusé si APP_ENV vaut production, si DEMO_MODE n'est pas activé, si une
intégration réelle est configurée ou si la base contient des données
réelles. Idempotent : une seconde exécution ne crée aucun doublon.
"""

import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.environment import demo_refusal_reason
from integrations.demo.connectors import build_demo_connectors, parse_anchor
from integrations.demo.dataset import build_dataset
from integrations.demo.gitbuilder import DemoRepositoryError, ensure_repository
from integrations.models import SyncRun
from integrations.services.summary import database_summary
from integrations.services.sync import SyncAlreadyRunning, SyncRefused, format_report, run_sync


class Command(BaseCommand):
    help = "Crée le jeu de démonstration local (fictif) et le synchronise par le moteur réel."

    def add_arguments(self, parser):
        parser.add_argument(
            "--anchor-date", default="",
            help="Date de référence AAAA-MM-JJ des données (défaut : 2026-12-15).",
        )
        parser.add_argument(
            "--reset", action="store_true",
            help="Reconstruire le dépôt Git de démonstration s'il diffère.",
        )
        parser.add_argument(
            "--no-sync", action="store_true",
            help="Créer uniquement le dépôt Git de démonstration.",
        )

    def handle(self, *args, **options):
        reason = demo_refusal_reason()
        if reason:
            raise CommandError(f"Mode démonstration refusé : {reason}")
        if SyncRun.objects.filter(is_demo=False).exists():
            raise CommandError(
                "La base contient des données issues de sources réelles : "
                "mode démonstration refusé."
            )

        try:
            anchor = parse_anchor(options["anchor_date"])
        except ValueError:
            raise CommandError("--anchor-date doit être au format AAAA-MM-JJ.") from None

        dataset = build_dataset(anchor)
        try:
            head, action = ensure_repository(
                settings.DEMO_GIT_PATH, dataset.commits, reset=options["reset"],
                anchor=anchor.isoformat(),
            )
        except DemoRepositoryError as exc:
            raise CommandError(str(exc)) from None

        self.stdout.write(
            f"Dépôt Git de démonstration {action} : {settings.DEMO_GIT_PATH} "
            f"({len(dataset.commits)} commits, HEAD {head[:12]})."
        )
        if options["no_sync"]:
            return

        try:
            report = run_sync(build_demo_connectors(dataset), trigger=SyncRun.Trigger.DEMO)
        except (SyncAlreadyRunning, SyncRefused) as exc:
            raise CommandError(str(exc)) from None

        self.stdout.write(format_report(report))
        self.stdout.write("Synthèse de la base :")
        self.stdout.write(json.dumps(database_summary(), ensure_ascii=False, indent=2))
        if report.status != SyncRun.Status.SUCCESS:
            raise CommandError("La synchronisation de démonstration est incomplète.")
