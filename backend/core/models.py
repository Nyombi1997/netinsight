"""Paramètres du portail modifiables par un administrateur."""

from datetime import time

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

WEEKDAYS = [
    (0, "Lundi"), (1, "Mardi"), (2, "Mercredi"), (3, "Jeudi"),
    (4, "Vendredi"), (5, "Samedi"), (6, "Dimanche"),
]


def parse_days(value):
    """'0,1,2' -> {0, 1, 2} (valeurs invalides ignorées)."""
    days = set()
    for part in (value or "").split(","):
        part = part.strip()
        if part.isdigit() and 0 <= int(part) <= 6:
            days.add(int(part))
    return days


class PortalSetting(models.Model):
    """Ligne unique (pk = 1) : horaires ouvrés et règles d'attribution."""

    working_days = models.CharField(
        "jours ouvrés", max_length=20, default="0,1,2,3,4",
        help_text="Numéros des jours (0 = lundi … 6 = dimanche), séparés par des virgules.",
    )
    working_hours_start = models.TimeField("début des horaires ouvrés", default=time(7, 30))
    working_hours_end = models.TimeField("fin des horaires ouvrés", default=time(18, 0))
    attribution_window_minutes = models.PositiveIntegerField(
        "fenêtre de corrélation (minutes)", default=120,
        help_text="Période précédant la détection d'un changement dans laquelle les "
                  "connexions aux équipements sont recherchées.",
    )
    updated_at = models.DateTimeField("modifié le", auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="modifié par", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        verbose_name = "paramètres du portail"
        verbose_name_plural = "paramètres du portail"

    def __str__(self):
        return "Paramètres du portail"

    def clean(self):
        if self.working_hours_start >= self.working_hours_end:
            raise ValidationError("La fin des horaires ouvrés doit suivre leur début.")
        if not parse_days(self.working_days):
            raise ValidationError("Indiquez au moins un jour ouvré.")

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj = cls.objects.filter(pk=1).first()
        return obj if obj is not None else cls(pk=1)

    @property
    def days(self):
        return parse_days(self.working_days)
