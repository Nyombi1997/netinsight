"""Choix des connecteurs selon l'environnement (réel ou démonstration)."""

from django.conf import settings

from core.environment import demo_refusal_reason

from .sync import SyncRefused, build_connectors


def connectors_for_environment():
    if settings.DEMO_MODE:
        reason = demo_refusal_reason()
        if reason:
            raise SyncRefused(reason)
        from integrations.demo.connectors import build_demo_connectors

        return build_demo_connectors()
    return build_connectors()
