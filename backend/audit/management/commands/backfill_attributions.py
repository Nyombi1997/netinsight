from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from audit.discovery import analyse
from core.locks import advisory_lock, LockNotAcquired
from integrations.models import SyncRun
from integrations.services.sync import LOCK_NAME


class Command(BaseCommand):
    help = "Réanalyser les versions Git locales en lecture seule."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--device")

    def handle(self, *args, **options):
        dry = options["dry_run"]
        try:
            with advisory_lock(LOCK_NAME):
                if settings.DEMO_MODE or SyncRun.objects.filter(is_demo=True).exists():
                    raise CommandError("Réanalyse interdite en démonstration.")
                result = analyse(options["device"], dry=dry)
        except LockNotAcquired:
            raise CommandError("Synchronisation en cours.") from None
        except CommandError:
            raise
        except Exception:
            raise CommandError("Réanalyse interrompue. Vérifier le dépôt et la base du portail.") from None
        self.stdout.write("Simulation sans écriture" if dry else "Réanalyse")
        for key, label in zip(
            "versions identified new existing added absent unchanged conflicts errors".split(),
            ["Versions analysées", "Intervenants identifiés", "Nouveaux intervenants",
             "Attributions existantes", "Attributions ajoutées", "Métadonnées absentes",
             "Métadonnées inchangées", "Conflits", "Erreurs d’analyse"]):
            self.stdout.write(f"{label} : {result[key]}")
