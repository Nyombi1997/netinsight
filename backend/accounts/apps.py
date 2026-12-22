from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _ensure_roles(sender, **kwargs):
    # Appelé après la migration de chaque application : les permissions
    # absentes à ce stade sont ignorées puis ajoutées aux appels suivants.
    from django.contrib.auth.models import Group

    from .roles import ensure_roles

    try:
        Group.objects.exists()
    except Exception:  # pragma: no cover - tables pas encore créées
        return
    ensure_roles(strict=False)


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
    verbose_name = "Comptes et profils"

    def ready(self):
        from django.db.models.signals import post_save

        post_save.connect(expire_disabled_sessions, sender="auth.User", dispatch_uid="accounts.expire_disabled")
        post_migrate.connect(_ensure_roles, dispatch_uid="accounts.ensure_roles")


def expire_disabled_sessions(sender, instance, raw=False, **kwargs):
    """Une réactivation ne doit pas restaurer les sessions antérieures."""
    if raw or instance.is_active:
        return
    from django.contrib.auth import SESSION_KEY
    from django.contrib.sessions.models import Session
    from django.utils import timezone

    now = timezone.now()
    active = Session.objects.filter(expire_date__gt=now)
    for session in active.iterator(chunk_size=100):
        if session.get_decoded().get(SESSION_KEY) == str(instance.pk):
            active.filter(pk=session.pk).update(expire_date=now)
