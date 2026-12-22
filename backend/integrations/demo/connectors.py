"""Connecteurs de démonstration : clients réels, transport local, dépôt fictif."""

from datetime import datetime, timezone

from django.conf import settings

from integrations.services.common import IntegrationError
from integrations.services.gitrepo import GitRepository
from integrations.services.netbox import NetBoxClient
from integrations.services.oxidized import OxidizedClient
from integrations.services.sync import Connectors, _Unavailable

from .dataset import (
    DEFAULT_ANCHOR,
    DEMO_TOKEN,
    NETBOX_HOST,
    NETBOX_URL,
    OXIDIZED_HOST,
    OXIDIZED_URL,
    build_dataset,
)
from .gitbuilder import legacy_history, read_anchor
from .transport import JsonTransport, paginated, session_with

DEMO_PAGE_SIZE = 50


def parse_anchor(value):
    """Date d'ancrage AAAA-MM-JJ (minuit UTC + 6 h), ou ancrage par défaut."""
    if not value:
        return DEFAULT_ANCHOR
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if len(value) == 10:
        moment = moment.replace(hour=6)
    return moment.astimezone(timezone.utc)


def demo_transport(dataset):
    transport = JsonTransport()
    transport.add(NETBOX_HOST, "/api/dcim/devices/",
                  paginated(dataset.devices, NETBOX_URL, "/api/dcim/devices/", token=DEMO_TOKEN))
    transport.add(NETBOX_HOST, "/api/dcim/sites/",
                  paginated(dataset.sites, NETBOX_URL, "/api/dcim/sites/", token=DEMO_TOKEN))
    transport.add(OXIDIZED_HOST, "/nodes.json", lambda request, params: (200, dataset.nodes))
    return transport


def build_demo_connectors(dataset=None, git_path=None):
    git_path = git_path or settings.DEMO_GIT_PATH
    if dataset is None:
        dataset = build_dataset(parse_anchor(read_anchor(git_path)), legacy=legacy_history(git_path))
    session = session_with(demo_transport(dataset))
    connectors = Connectors(is_demo=True)
    connectors.netbox = NetBoxClient(NETBOX_URL, DEMO_TOKEN, page_size=DEMO_PAGE_SIZE, session=session)
    connectors.oxidized = OxidizedClient(OXIDIZED_URL, session=session)
    try:
        connectors.git = GitRepository(git_path)
    except IntegrationError:
        connectors.git = _Unavailable(
            "Dépôt Git de démonstration absent : exécutez « python manage.py seed_demo »."
        )
    return connectors
