"""Horaires ouvrés : détermination des interventions hors horaires.

Les dates sont enregistrées en UTC et converties dans le fuseau du
portail (Africa/Kinshasa par défaut) avant comparaison.
"""

from django.utils import timezone

from .models import PortalSetting


class WorkingHours:
    def __init__(self, setting=None):
        setting = setting or PortalSetting.load()
        self.days = setting.days
        self.start = setting.working_hours_start
        self.end = setting.working_hours_end

    def is_off_hours(self, moment):
        """Vrai hors jours/horaires ouvrés ; None si la date est inconnue."""
        if moment is None:
            return None
        local = timezone.localtime(moment)
        if local.weekday() not in self.days:
            return True
        return not (self.start <= local.time() < self.end)

    def hour_is_working(self, hour):
        """Vrai si l'heure entière (heure locale) est majoritairement ouvrée, jours ouvrés."""
        middle = hour * 60 + 30
        start = self.start.hour * 60 + self.start.minute
        end = self.end.hour * 60 + self.end.minute
        return start <= middle < end

    def describe(self):
        from .models import WEEKDAYS

        names = [label for number, label in WEEKDAYS if number in self.days]
        return f"{', '.join(names)} de {self.start:%H:%M} à {self.end:%H:%M}"
