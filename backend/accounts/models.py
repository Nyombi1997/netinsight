"""Profil complémentaire des comptes du portail.

Le profil (Lecteur, Ingénieur, Administrateur) est porté par les groupes
Django (voir accounts.roles). UserProfile prépare la restriction future
d'un compte à certaines régions ou certains sites : aucun périmètre
renseigné signifie un accès à l'ensemble du parc.
"""

from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name="compte", on_delete=models.CASCADE,
        related_name="portal_profile",
    )
    job_title = models.CharField("fonction", max_length=150, blank=True)
    allowed_regions = models.ManyToManyField(
        "devices.Region", verbose_name="régions autorisées", blank=True, related_name="+",
    )
    allowed_sites = models.ManyToManyField(
        "devices.Site", verbose_name="sites autorisés", blank=True, related_name="+",
    )
    created_at = models.DateTimeField("créé le", auto_now_add=True)
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        verbose_name = "profil de compte"
        verbose_name_plural = "profils de comptes"
        permissions = [
            ("manage_users", "Gérer les comptes et leurs profils"),
        ]

    def __str__(self):
        return f"Profil de {self.user}"
