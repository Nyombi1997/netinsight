from django import forms

from core.models import WEEKDAYS
from devices.models import Region, Site

from .models import ChangeReview, MaintenanceWindow

INPUT = {"class": "input"}


class JustificationForm(forms.Form):
    ticket_reference = forms.CharField(label="Référence du ticket", max_length=64, required=False,
                                       widget=forms.TextInput(attrs={**INPUT, "placeholder": "ex. CHG-1044"}))
    description = forms.CharField(label="Description de l'intervention", max_length=2000, required=False,
                                  widget=forms.Textarea(attrs={"class": "textarea", "rows": 4}))
    planned_at = forms.DateTimeField(label="Date prévue de maintenance", required=False,
                                     input_formats=["%Y-%m-%dT%H:%M"],
                                     widget=forms.DateTimeInput(attrs={**INPUT, "type": "datetime-local"},
                                                                format="%Y-%m-%dT%H:%M"))

    def clean_ticket_reference(self):
        value = self.cleaned_data["ticket_reference"].strip()
        if value and not all(c.isalnum() or c in "-_./#" for c in value):
            raise forms.ValidationError("Caractères autorisés : lettres, chiffres, - _ . / #")
        return value

    def clean(self):
        data = super().clean()
        if not data.get("ticket_reference") and not (data.get("description") or "").strip():
            raise forms.ValidationError("Indiquez une référence de ticket ou une description de l'intervention.")
        return data


class DecisionForm(forms.Form):
    status = forms.ChoiceField(choices=[(s, l) for s, l in ChangeReview.Status.choices])
    comment = forms.CharField(label="Commentaire", max_length=500, required=False,
                              widget=forms.Textarea(attrs={"class": "textarea", "rows": 2}))


class MaintenanceWindowForm(forms.ModelForm):
    days = forms.TypedMultipleChoiceField(label="Jours", choices=WEEKDAYS, coerce=int,
                                          widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = MaintenanceWindow
        fields = ["name", "region", "site", "start_time", "end_time", "valid_from", "valid_until",
                  "is_active", "description"]
        widgets = {
            "name": forms.TextInput(attrs=INPUT),
            "region": forms.Select(attrs={"class": "select"}),
            "site": forms.Select(attrs={"class": "select"}),
            "start_time": forms.TimeInput(attrs={**INPUT, "type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={**INPUT, "type": "time"}, format="%H:%M"),
            "valid_from": forms.DateInput(attrs={**INPUT, "type": "date"}, format="%Y-%m-%d"),
            "valid_until": forms.DateInput(attrs={**INPUT, "type": "date"}, format="%Y-%m-%d"),
            "is_active": forms.CheckboxInput(attrs={"class": "checkbox"}),
            "description": forms.TextInput(attrs=INPUT),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["region"].queryset = Region.objects.order_by("name")
        self.fields["site"].queryset = Site.objects.order_by("name")
        self.fields["region"].empty_label = "Toutes les régions"
        self.fields["site"].empty_label = "Tous les sites"
        self.initial.setdefault("days", sorted(self.instance.days) if self.instance.pk else [0, 1, 2, 3, 4, 5, 6])

    def clean(self):
        data = super().clean()
        if data.get("region") and data.get("site"):
            raise forms.ValidationError("Choisissez une région OU un site (ou aucun pour tout le parc).")
        if data.get("start_time") and data.get("end_time") and data["start_time"] == data["end_time"]:
            raise forms.ValidationError("Le début et la fin de la fenêtre doivent différer.")
        if data.get("valid_from") and data.get("valid_until") and data["valid_until"] < data["valid_from"]:
            raise forms.ValidationError("La date de fin de validité précède la date de début.")
        return data

    def save(self, commit=True):
        self.instance.weekdays = ",".join(str(d) for d in sorted(self.cleaned_data["days"]))
        return super().save(commit)
