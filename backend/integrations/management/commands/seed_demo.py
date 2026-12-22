"""Données de démonstration locales, fictives et reproductibles.

Refusé si APP_ENV vaut production, si DEMO_MODE n'est pas activé, si une
intégration réelle est configurée ou si la base contient des données
réelles. Idempotent : une seconde exécution ne crée aucun doublon.
"""

import json
from datetime import datetime, timezone

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.environment import demo_refusal_reason
from integrations.demo.connectors import build_demo_connectors, parse_anchor
from integrations.demo.dataset import build_dataset
from integrations.demo.gitbuilder import DemoRepositoryError, ensure_repository, legacy_history, read_anchor
from integrations.models import SyncRun
from integrations.services.summary import database_summary
from integrations.services.sync import SyncAlreadyRunning, SyncRefused, format_report, run_sync


class Command(BaseCommand):
    help = "Crée le jeu de démonstration local (fictif) et le synchronise par le moteur réel."

    def add_arguments(self, parser):
        parser.add_argument(
            "--anchor-date", default="",
            help="Date de référence AAAA-MM-JJ des données (défaut : ancrage existant ou heure actuelle).",
        )
        parser.add_argument(
            "--reset", action="store_true",
            help="Reconstruire le dépôt Git de démonstration s'il diffère.",
        )
        parser.add_argument(
            "--no-sync", action="store_true",
            help="Créer uniquement le dépôt Git de démonstration.",
        )
        parser.add_argument(
            "--no-activity", action="store_true",
            help="Ne pas créer l'activité fictive (intervenants, journaux d'accès, justifications).",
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

        if options["reset"]:
            if settings.APP_ENV != "development":
                raise CommandError("Renouvellement réservé au développement local.")
            try:
                answer = input("Remplacer le dépôt fictif local ? Tapez RENOUVELER : ")
            except EOFError:
                answer = ""
            if answer != "RENOUVELER":
                raise CommandError("Renouvellement annulé.")
        saved = "" if options["reset"] else read_anchor(settings.DEMO_GIT_PATH)
        try:
            reference = options["anchor_date"] or saved
            anchor = parse_anchor(reference) if reference else datetime.now(timezone.utc).replace(second=0, microsecond=0)
        except ValueError:
            raise CommandError("--anchor-date doit être au format AAAA-MM-JJ.") from None

        legacy = not options["reset"] and legacy_history(settings.DEMO_GIT_PATH)
        dataset = build_dataset(anchor, legacy=legacy)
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

        if not options["no_activity"]:
            from integrations.demo.activity import seed_activity

            activity = seed_activity()
            self.stdout.write("Activité fictive (journaux d'accès, attributions, justifications) :")
            self.stdout.write(json.dumps(activity, ensure_ascii=False, indent=2))
