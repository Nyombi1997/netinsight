"""Initialise les profils Lecteur, Ingénieur et Administrateur (idempotent)."""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from accounts.roles import ROLE_DESCRIPTIONS, ensure_roles


class Command(BaseCommand):
    help = "Crée ou met à jour les groupes de profils et leurs permissions (idempotent)."

    def handle(self, *args, **options):
        try:
            report, _ = ensure_roles(strict=True)
        except LookupError as exc:
            raise CommandError(f"{exc}. Appliquez d'abord les migrations.") from None
        for role, (created, count) in report.items():
            state = "créé" if created else "mis à jour"
            self.stdout.write(f"- {role} : {state}, {count} permissions. {ROLE_DESCRIPTIONS[role]}")
        supers = get_user_model().objects.filter(is_superuser=True).count()
        self.stdout.write(f"Superutilisateurs conservés sans modification : {supers}.")
