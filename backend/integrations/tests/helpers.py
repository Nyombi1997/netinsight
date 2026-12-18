"""Utilitaires de test : réponses NetBox/Oxidized fictives et dépôts Git temporaires.

Aucun test n'utilise de service réel : toutes les requêtes HTTP passent
par JsonTransport (toute URL non déclarée est refusée).
"""

import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone

from django.db import connection

from integrations.demo.transport import JsonTransport, paginated, session_with
from integrations.services.common import AnomalyCollector
from integrations.services.gitrepo import GitRepository
from integrations.services.netbox import NetBoxClient
from integrations.services.oxidized import OxidizedClient
from integrations.services.sync import Connectors

NB_HOST = "netbox.test.invalid"
NB_URL = f"http://{NB_HOST}"
OX_HOST = "oxidized.test.invalid"
OX_URL = f"http://{OX_HOST}"
TOKEN = "nbt_TESTTOKEN.secret-value-0123456789"
CANARY = "VARS-CANARY-TEST-9f8e7d"
T0 = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def nb_site(site_id, name=None, region_id=1):
    region = None if region_id is None else {
        "id": region_id, "name": f"Région {region_id}", "slug": f"region-{region_id}",
    }
    return {"id": site_id, "name": name or f"SITE-{site_id:02d}", "slug": f"site-{site_id}",
            "region": region}


def nb_device(device_id, name, ip=None, site_id=1, type_id=1, manufacturer_id=1, **extra):
    data = {
        "id": device_id,
        "name": name,
        "device_type": {
            "id": type_id, "model": f"MODEL-{type_id}", "slug": f"model-{type_id}",
            "manufacturer": {"id": manufacturer_id, "name": f"Constructeur {manufacturer_id}",
                             "slug": f"constructeur-{manufacturer_id}"},
        },
        "role": {"id": 1, "name": "Routeur", "slug": "routeur"},
        "platform": {"id": 1, "name": "DemoOS", "slug": "demoos"},
        "serial": f"SN{device_id}",
        "site": {"id": site_id, "name": f"SITE-{site_id:02d}", "slug": f"site-{site_id}"},
        "primary_ip": {"id": device_id, "address": f"{ip}/24", "family": {"value": 4}} if ip else None,
        "primary_ip4": None,
        "primary_ip6": None,
        "status": {"value": "active", "label": "Active"},
        "last_updated": "2026-11-20T10:00:00.123456Z",
    }
    data.update(extra)
    return data


def ox_node(name, ip, status="success", start=None, duration=5.5, **extra):
    start = start or T0
    end = start + timedelta(seconds=duration)
    fmt = "%Y-%m-%d %H:%M:%S UTC"
    node = {
        "name": name, "full_name": name, "ip": ip, "group": None, "model": "ios",
        "last": {"start": start.strftime(fmt), "end": end.strftime(fmt), "status": status,
                 "time": duration},
        "vars": {"enable": CANARY, "password": CANARY},
        "mtime": "unknown", "status": status, "time": end.strftime(fmt),
    }
    node.update(extra)
    return node


class FakeSources:
    """Sources NetBox / Oxidized simulées, modifiables entre deux synchronisations."""

    def __init__(self, devices=None, sites=None, nodes=None, page_size=2):
        self.devices = list(devices or [])
        self.sites = list(sites if sites is not None else [nb_site(1), nb_site(2, region_id=2)])
        self.nodes = list(nodes or [])
        self.page_size = page_size
        self.netbox_handler = None
        self.oxidized_handler = None
        self.transport = JsonTransport()
        self.transport.add(NB_HOST, "/api/dcim/devices/", self._devices)
        self.transport.add(NB_HOST, "/api/dcim/sites/", self._sites)
        self.transport.add(OX_HOST, "/nodes.json", self._nodes)

    def _devices(self, request, params):
        if self.netbox_handler:
            return self.netbox_handler(request, params)
        return paginated(self.devices, NB_URL, "/api/dcim/devices/", token=TOKEN)(request, params)

    def _sites(self, request, params):
        return paginated(self.sites, NB_URL, "/api/dcim/sites/", token=TOKEN)(request, params)

    def _nodes(self, request, params):
        if self.oxidized_handler:
            return self.oxidized_handler(request, params)
        return 200, self.nodes

    def netbox(self):
        return NetBoxClient(NB_URL, TOKEN, page_size=self.page_size,
                            session=session_with(self.transport))

    def oxidized(self):
        return OxidizedClient(OX_URL, session=session_with(self.transport))

    def connectors(self, git_path=None):
        return Connectors(
            netbox=self.netbox(), oxidized=self.oxidized(),
            git=GitRepository(git_path) if git_path else None,
        )


def collector(stage="netbox"):
    return AnomalyCollector(stage)


class WorkRepo:
    """Dépôt Git temporaire de test (jamais le dépôt Oxidized)."""

    def __init__(self, bare_clone=False):
        self.tmp = tempfile.mkdtemp(prefix="cp-git-test-")
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.work)
        self.clock = T0 - timedelta(days=30)
        self.git("init", "-q", "-b", "main")

    @property
    def path(self):
        return self.work

    def env(self, when=None):
        stamp = f"@{int((when or self.clock).timestamp())} +0000"
        return {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": self.tmp,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp,
        }

    def git(self, *args, when=None):
        result = subprocess.run(
            ["git", "-C", self.work, "-c", "commit.gpgsign=false", *args],
            capture_output=True, env=self.env(when), check=True,
        )
        return result.stdout.decode().strip()

    def write(self, path, lines):
        full = os.path.join(self.work, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")

    def remove(self, path):
        self.git("rm", "-q", path)

    def move(self, old, new):
        self.git("mv", old, new)

    def commit(self, message="update", when=None):
        self.clock = when or (self.clock + timedelta(hours=6))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, when=self.clock)
        return self.git("rev-parse", "HEAD")

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def config_lines(hostname, extra=0, marker="CONTENU-CONFIG-SECRET-XYZ"):
    lines = [f"hostname {hostname}", f"snmp-server community {marker} ro"]
    lines += [f"interface Gi0/{i}" for i in range(5 + extra)]
    return lines


def database_contains(value):
    """Vrai si une valeur apparaît dans une table de l'application (contrôle des fuites)."""
    tables = [t for t in connection.introspection.table_names()
              if t.split("_", 1)[0] in {"devices", "integrations", "configurations"}]
    with connection.cursor() as cursor:
        for table in tables:
            cursor.execute(f'SELECT * FROM "{table}"')  # noqa: S608 - noms issus de l'introspection
            for row in cursor.fetchall():
                if value in repr(row):
                    return True
    return False
