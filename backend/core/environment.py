"""Garde-fous liés à l'environnement d'exécution (local / production)."""

from django.conf import settings


def is_production():
    return getattr(settings, "APP_ENV", "production") != "development"


def real_integrations_configured():
    """Noms des intégrations réelles configurées (URL ou chemin renseigné)."""
    configured = []
    if getattr(settings, "NETBOX_URL", ""):
        configured.append("NETBOX_URL")
    if getattr(settings, "OXIDIZED_URL", ""):
        configured.append("OXIDIZED_URL")
    if getattr(settings, "OXIDIZED_GIT_PATH", ""):
        configured.append("OXIDIZED_GIT_PATH")
    return configured


def demo_refusal_reason():
    """Motif de refus du mode démonstration, ou None s'il est autorisé.

    Le mode démonstration exige : APP_ENV égal à development,
    DEMO_MODE activé et aucune intégration réelle configurée.
    """
    if is_production():
        return "APP_ENV de production ou inconnu : le mode démonstration est interdit."
    if not getattr(settings, "DEMO_MODE", False):
        return "DEMO_MODE n'est pas activé dans l'environnement."
    configured = real_integrations_configured()
    if configured:
        return (
            "Des intégrations réelles sont configurées ("
            + ", ".join(configured)
            + ") : le mode démonstration est refusé."
        )
    return None
