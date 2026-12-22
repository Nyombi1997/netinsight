from django import forms

from .models import WEEKDAYS, PortalSetting


class PortalSettingForm(forms.ModelForm):
    days = forms.TypedMultipleChoiceField(label="Jours ouvrés", choices=WEEKDAYS, coerce=int,
                                          widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = PortalSetting
        fields = ["working_hours_start", "working_hours_end", "attribution_window_minutes"]
        widgets = {
            "working_hours_start": forms.TimeInput(attrs={"class": "input", "type": "time"}, format="%H:%M"),
            "working_hours_end": forms.TimeInput(attrs={"class": "input", "type": "time"}, format="%H:%M"),
            "attribution_window_minutes": forms.NumberInput(attrs={"class": "input", "min": 5, "max": 1440}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["days"] = sorted(self.instance.days)

    def clean_attribution_window_minutes(self):
        value = self.cleaned_data["attribution_window_minutes"]
        if not 5 <= value <= 1440:
            raise forms.ValidationError("Valeur comprise entre 5 et 1440 minutes.")
        return value

    def clean(self):
        data = super().clean()
        if data.get("working_hours_start") and data.get("working_hours_end") \
                and data["working_hours_start"] >= data["working_hours_end"]:
            raise forms.ValidationError("La fin des horaires ouvrés doit suivre leur début.")
        if not data.get("days"):
            raise forms.ValidationError("Indiquez au moins un jour ouvré.")
        return data

    def save(self, commit=True):
        self.instance.working_days = ",".join(str(d) for d in sorted(self.cleaned_data["days"]))
        return super().save(commit)
