from django.apps import apps
from django.core.management.base import BaseCommand, CommandError

from core.environment import is_production


class Command(BaseCommand):
    help = "Refuse les enregistrements de démonstration en production."

    def handle(self, **options):
        if is_production():
            for model in apps.get_models():
                if any(field.name == "is_demo" for field in model._meta.local_fields):
                    if model.objects.filter(is_demo=True).exists():
                        raise CommandError("Données de démonstration détectées. Démarrage refusé.")
