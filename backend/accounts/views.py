"""Compte personnel et gestion des comptes du portail (profil Administrateur)."""

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from audit.models import AuditEvent
from audit.services import require_audit
from core.listing import PAGE_SIZES, paginate
from core.permissions import require_perm

from .forms import AdminSetPasswordForm, UserForm
from .models import UserProfile
from .roles import ADMIN, ROLES, role_of, set_role

User = get_user_model()


def profile(request):
    user = request.user
    recent = AuditEvent.objects.filter(user=user, action__in=AuditEvent.CONNECTION_ACTIONS).order_by("-occurred_at")[:10]
    profile_obj = UserProfile.objects.filter(user=user).prefetch_related("allowed_regions", "allowed_sites").first()
    return render(request, "accounts/profile.html", {"recent": recent, "profile": profile_obj})


@transaction.atomic
def password_change(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    for field in form.fields.values():
        field.widget.attrs["class"] = "input"
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        require_audit(AuditEvent.Action.PASSWORD_CHANGE, request=request, obj=user)
        messages.success(request, "Votre mot de passe a été modifié.")
        return redirect("accounts:profile")
    return render(request, "accounts/password_change.html", {"form": form})


@require_perm("accounts.manage_users")
def user_list(request):
    users = User.objects.prefetch_related("groups").order_by("username")
    text = (request.GET.get("q") or "").strip()[:100]
    if text:
        users = users.filter(Q(username__icontains=text) | Q(first_name__icontains=text)
                             | Q(last_name__icontains=text) | Q(email__icontains=text))
    role = request.GET.get("profil")
    if role in ROLES:
        users = users.filter(groups__name=role) if role != ADMIN else users.filter(
            Q(groups__name=role) | Q(is_superuser=True))
    elif role == "aucun":
        users = users.filter(groups__isnull=True, is_superuser=False)
    if request.GET.get("etat") == "actifs":
        users = users.filter(is_active=True)
    elif request.GET.get("etat") == "inactifs":
        users = users.filter(is_active=False)
    page = paginate(request, users.distinct())
    for user in page:
        user.portal_role = role_of(user)
    return render(request, "accounts/users.html", {"page_obj": page, "page_sizes": PAGE_SIZES, "roles": ROLES})


def _guard_target(request, target):
    """Un administrateur non superutilisateur ne modifie pas un superutilisateur."""
    if target.is_superuser and not request.user.is_superuser:
        raise PermissionDenied


@require_perm("accounts.manage_users")
@transaction.atomic
def user_edit(request, pk=None):
    target = get_object_or_404(User, pk=pk) if pk else User()
    if pk:
        _guard_target(request, target)
    profile_obj = UserProfile.objects.filter(user=target).first() if pk else None
    initial = {}
    if pk:
        initial = {"role": role_of(target) or "", "job_title": profile_obj.job_title if profile_obj else "",
                   "allowed_regions": profile_obj.allowed_regions.all() if profile_obj else [],
                   "allowed_sites": profile_obj.allowed_sites.all() if profile_obj else []}
    before = {"profil": role_of(target) if pk else None, "actif": target.is_active if pk else None,
              "regions": sorted(r.pk for r in initial.get("allowed_regions", [])),
              "sites": sorted(s.pk for s in initial.get("allowed_sites", []))}
    form = UserForm(request.POST or None, instance=target, initial=initial, creating=not pk)
    if request.method == "POST" and form.is_valid():
        if pk and target.pk == request.user.pk:
            if not form.cleaned_data["is_active"]:
                form.add_error("is_active", "Vous ne pouvez pas désactiver votre propre compte.")
            if form.cleaned_data["role"] != ADMIN and not target.is_superuser:
                form.add_error("role", "Vous ne pouvez pas retirer votre propre profil Administrateur.")
        if not form.errors:
            with transaction.atomic():
                user = form.save(commit=False)
                if not pk:
                    user.set_password(form.cleaned_data["password1"])
                user.save()
                set_role(user, form.cleaned_data["role"])
                prof, _ = UserProfile.objects.get_or_create(user=user)
                prof.job_title = form.cleaned_data["job_title"]
                prof.save()
                prof.allowed_regions.set(form.cleaned_data["allowed_regions"])
                prof.allowed_sites.set(form.cleaned_data["allowed_sites"])
            after = {"profil": form.cleaned_data["role"], "actif": user.is_active,
                     "regions": sorted(r.pk for r in form.cleaned_data["allowed_regions"]),
                     "sites": sorted(s.pk for s in form.cleaned_data["allowed_sites"])}
            action = AuditEvent.Action.USER_UPDATE if pk else AuditEvent.Action.USER_CREATE
            require_audit(action, request=request, obj=user, object_repr=user.get_username(),
                      details={"avant": before, "apres": after})
            if pk and before != after:
                require_audit(AuditEvent.Action.PERMISSION_CHANGE, request=request, obj=user,
                          object_repr=user.get_username(),
                          message="Droits du compte modifiés", details={"avant": before, "apres": after})
            messages.success(request, f"Compte « {user.get_username()} » enregistré.")
            return redirect("accounts:users")
    return render(request, "accounts/user_form.html", {"form": form, "target": target if pk else None})


@require_perm("accounts.manage_users")
@transaction.atomic
def user_password(request, pk):
    target = get_object_or_404(User, pk=pk)
    _guard_target(request, target)
    form = AdminSetPasswordForm(target, request.POST or None)
    for field in form.fields.values():
        field.widget.attrs["class"] = "input"
    if request.method == "POST" and form.is_valid():
        target.set_password(form.cleaned_data["password1"])
        target.save(update_fields=["password"])
        require_audit(AuditEvent.Action.PASSWORD_RESET, request=request, obj=target, object_repr=target.get_username())
        messages.success(request, f"Mot de passe de « {target.get_username()} » réinitialisé.")
        return redirect("accounts:users")
    return render(request, "accounts/user_password.html", {"form": form, "target": target})


@require_perm("accounts.manage_users", "audit.view_auditevent")
def user_activity(request, pk):
    target = get_object_or_404(User, pk=pk)
    events = AuditEvent.objects.filter(Q(user_id=target.pk) | Q(username=target.get_username())).order_by("-occurred_at")
    return render(request, "accounts/user_activity.html", {
        "target": target, "page_obj": paginate(request, events, default=50), "page_sizes": PAGE_SIZES,
        "target_role": role_of(target)})
