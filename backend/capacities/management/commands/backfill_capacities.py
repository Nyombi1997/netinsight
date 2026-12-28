from django.core.management.base import BaseCommand, CommandError
from core.locks import LockNotAcquired
from capacities.engine import run


class Command(BaseCommand):
    help = "Analyse chronologique des capacités depuis le lecteur masqué"

    def add_arguments(self, parser):
        parser.add_argument("--device")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--rebuild", action="store_true")
        parser.add_argument("--batch", type=int, default=100)

    def handle(self, **options):
        if not 1 <= options["batch"] <= 1000:
            raise CommandError("Lot attendu entre 1 et 1000")
        try:
            report = run(options["device"], options["dry_run"], options["rebuild"], options["batch"])
        except LockNotAcquired:
            raise CommandError("Analyse déjà en cours") from None
        for label, count in report.items():
            self.stdout.write(f"{label} : {count}")
        if any(k.startswith("erreurs") for k in report):
            raise CommandError("Analyse partielle, relancer pour reprendre.")
