from django import forms
from django.contrib.auth import get_user_model, password_validation

from devices.models import Region, Site

from .roles import ROLE_DESCRIPTIONS, ROLES

INPUT = {"class": "input"}


class UserForm(forms.ModelForm):
    role = forms.ChoiceField(label="Profil", choices=[(r, r) for r in ROLES], widget=forms.RadioSelect)
    job_title = forms.CharField(label="Fonction", max_length=150, required=False, widget=forms.TextInput(attrs=INPUT))
    allowed_regions = forms.ModelMultipleChoiceField(
        label="Régions autorisées", queryset=Region.objects.order_by("name"), required=False,
        widget=forms.SelectMultiple(attrs={"class": "select h-32"}),
        help_text="Aucune sélection (régions et sites) : accès à tout le parc.")
    allowed_sites = forms.ModelMultipleChoiceField(
        label="Sites autorisés", queryset=Site.objects.order_by("name"), required=False,
        widget=forms.SelectMultiple(attrs={"class": "select h-32"}))
    password1 = forms.CharField(label="Mot de passe initial", required=False, strip=False,
                                widget=forms.PasswordInput(attrs={**INPUT, "autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirmation", required=False, strip=False,
                                widget=forms.PasswordInput(attrs={**INPUT, "autocomplete": "new-password"}))

    class Meta:
        model = get_user_model()
        fields = ["username", "first_name", "last_name", "email", "is_active"]
        widgets = {
            "username": forms.TextInput(attrs={**INPUT, "autocomplete": "off"}),
            "first_name": forms.TextInput(attrs=INPUT),
            "last_name": forms.TextInput(attrs=INPUT),
            "email": forms.EmailInput(attrs=INPUT),
            "is_active": forms.CheckboxInput(attrs={"class": "checkbox"}),
        }

    def __init__(self, *args, creating=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.creating = creating
        self.role_descriptions = ROLE_DESCRIPTIONS
        if creating:
            self.fields["password1"].required = True
            self.fields["password2"].required = True
        else:
            del self.fields["password1"]
            del self.fields["password2"]
            self.fields["username"].disabled = True

    def clean(self):
        data = super().clean()
        if self.creating:
            p1, p2 = data.get("password1"), data.get("password2")
            if p1 and p2 and p1 != p2:
                self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
            elif p1:
                user = self.instance
                user.username = data.get("username", "")
                try:
                    password_validation.validate_password(p1, user)
                except forms.ValidationError as exc:
                    self.add_error("password1", exc)
        return data


class AdminSetPasswordForm(forms.Form):
    password1 = forms.CharField(label="Nouveau mot de passe", strip=False,
                                widget=forms.PasswordInput(attrs={**INPUT, "autocomplete": "new-password"}))
    password2 = forms.CharField(label="Confirmation", strip=False,
                                widget=forms.PasswordInput(attrs={**INPUT, "autocomplete": "new-password"}))

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        if data.get("password1") != data.get("password2"):
            raise forms.ValidationError("Les deux mots de passe ne correspondent pas.")
        if data.get("password1"):
            password_validation.validate_password(data["password1"], self.user)
        return data
