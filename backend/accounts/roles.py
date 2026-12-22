"""Profils du portail : groupes Django et permissions associées.

ensure_roles() est idempotente : elle crée les trois groupes s'ils
n'existent pas et leur attribue exactement les permissions ci-dessous.
Elle est appelée après chaque migration (signal post_migrate) et par la
commande « python manage.py init_roles ». Les comptes existants (dont
les superutilisateurs) ne sont jamais modifiés.
"""

from django.contrib.auth.models import Group, Permission

READER = "Lecteur"
ENGINEER = "Ingénieur"
ADMIN = "Administrateur"
ROLES = (READER, ENGINEER, ADMIN)

ROLE_DESCRIPTIONS = {
    READER: "Tableau de bord, inventaire, statistiques et statuts des sauvegardes. "
            "Aucun accès au contenu ni aux différences des configurations.",
    ENGINEER: "Droits du lecteur, configurations masquées, historique, comparaison, "
              "recherche dans les configurations et justification des changements.",
    ADMIN: "Droits de l'ingénieur, gestion des comptes, journal d'audit, connexions "
           "des utilisateurs, validation des justifications et paramètres.",
}

READER_PERMISSIONS = [
    "devices.view_device", "devices.view_site", "devices.view_region",
    "devices.view_manufacturer", "devices.view_devicetype",
    "integrations.view_oxidizednode", "integrations.view_collectionresult",
    "integrations.view_syncanomaly", "integrations.view_sourcestate",
    "configurations.view_configversion", "configurations.view_changestatistic",
]

ENGINEER_PERMISSIONS = READER_PERMISSIONS + [
    "configurations.view_config_content", "configurations.compare_versions",
    "configurations.search_config", "devices.export_devices",
    "integrations.view_syncrun",
    "audit.view_changereview", "audit.justify_change",
    "audit.view_operator", "audit.view_deviceaccessevent", "audit.view_changeattribution",
    "audit.view_logsource", "audit.view_maintenancewindow",
]

ADMIN_PERMISSIONS = ENGINEER_PERMISSIONS + [
    "accounts.manage_users", "accounts.view_userprofile",
    "auth.view_user", "auth.view_group",
    "audit.view_auditevent", "audit.validate_change",
    "audit.add_maintenancewindow", "audit.change_maintenancewindow",
    "audit.delete_maintenancewindow",
    "core.view_portalsetting", "core.change_portalsetting",
]

ROLE_PERMISSIONS = {
    READER: READER_PERMISSIONS,
    ENGINEER: ENGINEER_PERMISSIONS,
    ADMIN: ADMIN_PERMISSIONS,
}


def ensure_roles(strict=True):
    """Crée/met à jour les groupes. Renvoie {groupe: (créé, nb permissions)}."""
    report, all_missing = {}, set()
    requested = {name.split(".", 1)[1] for names in ROLE_PERMISSIONS.values() for name in names}
    available = {f"{p.content_type.app_label}.{p.codename}": p
                 for p in Permission.objects.filter(codename__in=requested).select_related("content_type")}
    for role, names in ROLE_PERMISSIONS.items():
        perms = [available[name] for name in names if name in available]
        missing = sorted(set(names) - available.keys())
        all_missing.update(missing)
        if missing and strict:
            raise LookupError("Permissions introuvables : " + ", ".join(sorted(missing)))
        group, created = Group.objects.get_or_create(name=role)
        group.permissions.set(perms)
        report[role] = (created, len(perms))
    return report, sorted(all_missing)


def role_of(user):
    """Profil le plus élevé du compte (superutilisateur = Administrateur)."""
    if user is None or not user.is_authenticated:
        return None
    if user.is_superuser:
        return ADMIN
    cached = getattr(user, "_portal_role", "__unset__")
    if cached != "__unset__":
        return cached
    names = {group.name for group in user.groups.all()}
    role = next((r for r in (ADMIN, ENGINEER, READER) if r in names), None)
    user._portal_role = role
    return role


def set_role(user, role):
    """Remplace le profil du compte (les autres groupes sont conservés)."""
    if role not in ROLES:
        raise ValueError(f"Profil inconnu : {role}")
    user.groups.remove(*Group.objects.filter(name__in=ROLES))
    user.groups.add(Group.objects.get(name=role))
    user._portal_role = role
