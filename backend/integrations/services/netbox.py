"""Connecteur NetBox (lecture seule) et import des métadonnées.

Endpoints utilisés : /api/dcim/sites/ et /api/dcim/devices/.
Authentification : en-tête « Authorization: Bearer <jeton> ».

Protection du jeton :
- les redirections ne sont jamais suivies ;
- les URL de pagination (`next`) sont reconstruites sur l'origine
  configurée : seuls leur chemin et leurs paramètres sont repris, et le
  chemin doit rester sous /api/. Le jeton ne peut donc jamais partir
  vers un autre domaine ;
- les messages d'erreur ne contiennent ni le jeton ni le corps des
  réponses.
"""

import logging
from collections import defaultdict
from urllib.parse import urlencode, urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from core.timeutils import parse_datetime_utc
from devices.models import Device, DeviceType, Manufacturer, Region, Site
from integrations.models import Source, SyncAnomaly

from .common import (
    IncompleteData,
    IntegrationError,
    SourceNotConfigured,
    SourceUnavailable,
    StepStats,
    clean_ip,
    nested,
    normalize_name,
    positive_int,
    removal_allowed,
    save_if_changed,
    text,
)

logger = logging.getLogger("integrations.netbox")

MAX_PAGES = 10_000


def build_session(retries=2):
    session = requests.Session()
    retry = Retry(
        total=retries, connect=retries, read=retries, status=retries,
        backoff_factor=1, status_forcelist=(502, 503, 504),
        allowed_methods=frozenset({"GET"}), raise_on_status=False,
        respect_retry_after_header=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


class NetBoxClient:
    def __init__(self, base_url, token, timeout=30, verify=True, page_size=200, session=None):
        if not base_url or not token:
            raise SourceNotConfigured("NetBox n'est pas configuré (NETBOX_URL ou NETBOX_TOKEN vide).")
        parts = urlsplit(base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise SourceNotConfigured("NETBOX_URL invalide : schéma http(s) et hôte requis.")
        if parts.username or parts.password:
            raise SourceNotConfigured("NETBOX_URL ne doit pas contenir d'identifiants.")
        self.scheme = parts.scheme
        self.netloc = parts.netloc
        self.base_path = parts.path.rstrip("/")
        self._token = token
        self.timeout = (min(10.0, float(timeout)), float(timeout))
        self.verify = verify
        self.page_size = max(1, min(int(page_size), 1000))
        self.session = session or build_session()
        self.foreign_next_links = 0

    def __repr__(self):  # jamais le jeton
        return f"NetBoxClient({self.scheme}://{self.netloc}{self.base_path})"

    def _url(self, path, query=""):
        return urlunsplit((self.scheme, self.netloc, self.base_path + path, query, ""))

    def _safe_next(self, next_url):
        """URL de page suivante reconstruite sur l'origine configurée."""
        parts = urlsplit(next_url)
        if (parts.scheme, parts.netloc) != (self.scheme, self.netloc):
            self.foreign_next_links += 1
        path = parts.path
        if not path.startswith(self.base_path + "/api/") or ".." in path.split("/"):
            raise IncompleteData("Lien de pagination NetBox inattendu : pagination interrompue.")
        return self._url(path[len(self.base_path):], parts.query)

    def _get_json(self, url, endpoint):
        try:
            response = self.session.get(
                url,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Accept": "application/json",
                },
                timeout=self.timeout,
                verify=self.verify,
                allow_redirects=False,
            )
        except requests.Timeout:
            raise SourceUnavailable(f"NetBox : délai d'attente dépassé sur {endpoint}.") from None
        except requests.RequestException as exc:
            raise SourceUnavailable(
                f"NetBox injoignable sur {endpoint} ({exc.__class__.__name__})."
            ) from None

        status = response.status_code
        if 300 <= status < 400:
            raise IntegrationError(
                f"NetBox a répondu par une redirection (HTTP {status}) sur {endpoint} : "
                "refusée pour protéger le jeton. Vérifiez NETBOX_URL."
            )
        if status in (401, 403):
            raise IntegrationError(f"NetBox a refusé l'accès (HTTP {status}) sur {endpoint} : vérifiez le jeton.")
        if status >= 400:
            raise SourceUnavailable(f"NetBox a répondu HTTP {status} sur {endpoint}.")
        try:
            return response.json()
        except ValueError:
            raise IncompleteData(f"Réponse NetBox non JSON sur {endpoint}.") from None

    def paginate(self, endpoint, params=None):
        """Toutes les pages d'un endpoint. Renvoie (objets, total annoncé).

        Une erreur sur n'importe quelle page interrompt tout : aucune
        donnée partielle n'est renvoyée.
        """
        query = urlencode({**(params or {}), "limit": self.page_size, "offset": 0})
        url = self._url(endpoint, query)
        results, seen_ids, visited = [], set(), set()
        expected = None
        duplicates = 0
        for _ in range(MAX_PAGES):
            if url in visited:
                raise IncompleteData(f"Boucle de pagination NetBox sur {endpoint}.")
            visited.add(url)
            data = self._get_json(url, endpoint)
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                raise IncompleteData(f"Format de réponse NetBox inattendu sur {endpoint}.")
            if expected is None and isinstance(data.get("count"), int):
                expected = data["count"]
            for item in data["results"]:
                if not isinstance(item, dict):
                    self.invalid_items = True
                    continue
                object_id = positive_int(item.get("id"))
                if object_id is not None and object_id in seen_ids:
                    duplicates += 1
                    continue
                if object_id is not None:
                    seen_ids.add(object_id)
                results.append(item)
            next_url = data.get("next")
            if not next_url:
                return results, expected, duplicates
            if not isinstance(next_url, str):
                raise IncompleteData(f"Lien de pagination NetBox invalide sur {endpoint}.")
            url = self._safe_next(next_url)
        raise IncompleteData(f"Trop de pages NetBox sur {endpoint}.")

    def fetch_sites(self):
        return self.paginate("/api/dcim/sites/")

    def fetch_devices(self):
        # config_context est volumineux et inutile au portail.
        return self.paginate("/api/dcim/devices/", {"exclude": "config_context"})


def _status(value):
    if isinstance(value, dict):
        return text(value.get("value"), 50), text(value.get("label"), 100)
    raw = text(value, 50)
    return raw, raw


def _name_of(value, max_length=100):
    data = value if isinstance(value, dict) else {}
    return text(data.get("name") or data.get("display"), max_length)


class _Upserter:
    """Création / mise à jour des objets de référence avec cache."""

    def __init__(self, stats, now):
        self.stats = stats
        self.now = now
        self.regions = {o.netbox_id: o for o in Region.objects.filter(netbox_id__isnull=False)}
        self.sites = {o.netbox_id: o for o in Site.objects.filter(netbox_id__isnull=False)}
        self.manufacturers = {o.netbox_id: o for o in Manufacturer.objects.filter(netbox_id__isnull=False)}
        self.types = {o.netbox_id: o for o in DeviceType.objects.filter(netbox_id__isnull=False)}
        self.touched = set()
        self.counts = defaultdict(lambda: defaultdict(int))

    def _upsert(self, cache, model, netbox_id, values):
        key = (model, netbox_id)
        obj = cache.get(netbox_id)
        if key in self.touched:
            return obj
        if obj is None:
            obj = model(netbox_id=netbox_id, first_seen_at=self.now)
            cache[netbox_id] = obj
        result = save_if_changed(obj, values, always={"last_seen_at": self.now})
        self.touched.add(key)
        self.counts[model._meta.model_name][result] += 1
        return obj

    def region(self, data):
        region_id = positive_int(data.get("id")) if isinstance(data, dict) else None
        if region_id is None:
            return None
        return self._upsert(self.regions, Region, region_id, {
            "name": text(data.get("name"), 200) or f"Région {region_id}",
            "slug": text(data.get("slug"), 200),
        })

    def site(self, data, with_region=False):
        site_id = positive_int(data.get("id")) if isinstance(data, dict) else None
        if site_id is None:
            return None
        if not with_region and site_id in self.sites and (Site, site_id) in self.touched:
            return self.sites[site_id]
        values = {
            "name": text(data.get("name"), 200) or f"Site {site_id}",
            "slug": text(data.get("slug"), 200),
        }
        if with_region:
            region = self.region(nested(data, "region"))
            values["region_id"] = region.pk if region else None
        elif site_id in self.sites:
            # Site imbriqué d'un équipement : la région n'y figure pas.
            values["region_id"] = self.sites[site_id].region_id
        return self._upsert(self.sites, Site, site_id, values)

    def manufacturer(self, data):
        manufacturer_id = positive_int(data.get("id"))
        if manufacturer_id is None:
            return None
        return self._upsert(self.manufacturers, Manufacturer, manufacturer_id, {
            "name": text(data.get("name"), 200) or f"Constructeur {manufacturer_id}",
            "slug": text(data.get("slug"), 200),
        })

    def device_type(self, data):
        type_id = positive_int(data.get("id"))
        if type_id is None:
            return None
        manufacturer = self.manufacturer(nested(data, "manufacturer"))
        return self._upsert(self.types, DeviceType, type_id, {
            "model": text(data.get("model") or data.get("display"), 200) or f"Type {type_id}",
            "slug": text(data.get("slug"), 200),
            "manufacturer_id": manufacturer.pk if manufacturer else None,
        })


def import_netbox(client, anomalies, now):
    """Importe sites et équipements. Ne supprime jamais rien.

    Les équipements absents de la réponse ne sont archivés que si la
    réponse est complète et si leur proportion reste sous le seuil
    SYNC_MAX_REMOVAL_RATIO.
    """
    stats = StepStats()
    client.invalid_items = False
    sites, sites_expected, site_duplicates = client.fetch_sites()
    devices, devices_expected, duplicates = client.fetch_devices()

    upserter = _Upserter(stats, now)
    for site in sites:
        upserter.site(site, with_region=True)

    existing = {d.netbox_id: d for d in Device.objects.filter(netbox_id__isnull=False)}
    previously_present = sum(1 for d in existing.values() if d.in_netbox)
    seen_ids = set()

    for raw in devices:
        stats.analysed += 1
        netbox_id = positive_int(raw.get("id"))
        if netbox_id is None:
            anomalies.add(
                SyncAnomaly.Kind.INCOMPLETE_DATA, f"device-without-id:{stats.analysed}",
                "Équipement NetBox sans identifiant ignoré.",
            )
            continue
        seen_ids.add(netbox_id)

        name = text(raw.get("name"), 255)
        if not name:
            anomalies.add(
                SyncAnomaly.Kind.INCOMPLETE_DATA, f"device-without-name:{netbox_id}",
                f"Équipement NetBox #{netbox_id} sans nom : rapprochement par nom impossible.",
                severity=SyncAnomaly.Severity.INFO,
            )

        primary = nested(raw, "primary_ip") or nested(raw, "primary_ip4") or nested(raw, "primary_ip6")
        status_value, status_label = _status(raw.get("status"))
        site = upserter.site(nested(raw, "site"))
        device_type = upserter.device_type(nested(raw, "device_type"))
        role = raw.get("role") if raw.get("role") is not None else raw.get("device_role")

        values = {
            "name": name,
            "normalized_name": normalize_name(name),
            "primary_ip": clean_ip(primary.get("address")),
            "site_id": site.pk if site else None,
            "device_type_id": device_type.pk if device_type else None,
            "role": _name_of(role),
            "platform": _name_of(raw.get("platform")),
            "serial": text(raw.get("serial"), 100),
            "netbox_status": status_value,
            "netbox_status_label": status_label,
            "netbox_last_updated": parse_datetime_utc(raw.get("last_updated")),
            "in_netbox": True,
            "netbox_missing_since": None,
            "archived_at": None,
        }
        device = existing.get(netbox_id)
        if device is None:
            device = Device(netbox_id=netbox_id, first_seen_at=now)
            existing[netbox_id] = device
        stats.count(save_if_changed(device, values, always={"last_seen_at": now}))

    complete = (bool(seen_ids) and not (duplicates or site_duplicates or client.invalid_items)
                and len(seen_ids) == len(devices)
                and all(positive_int(site.get("id")) is not None for site in sites))
    if devices_expected is not None and devices_expected != len(seen_ids):
        complete = False
        anomalies.add(
            SyncAnomaly.Kind.INCOMPLETE_DATA, "device-count-mismatch",
            f"NetBox annonce {devices_expected} équipements mais {len(seen_ids)} ont été reçus "
            "(données modifiées pendant la lecture ?) : aucun équipement n'est archivé.",
        )
    if sites_expected is not None and sites_expected != len(sites):
        complete = False
        anomalies.add(
            SyncAnomaly.Kind.INCOMPLETE_DATA, "site-count-mismatch",
            f"NetBox annonce {sites_expected} sites mais {len(sites)} ont été reçus.",
            severity=SyncAnomaly.Severity.INFO,
        )

    present_before = {i for i, d in existing.items() if d.in_netbox and d.pk and i not in seen_ids}
    archived = 0
    if present_before:
        if complete and removal_allowed(previously_present, len(present_before), len(seen_ids)):
            for netbox_id in present_before:
                device = existing[netbox_id]
                device.in_netbox = False
                device.netbox_missing_since = device.netbox_missing_since or now
                device.archived_at = device.archived_at or now
                device.save(update_fields=["in_netbox", "netbox_missing_since", "archived_at", "updated_at"])
                archived += 1
                stats.updated += 1
        else:
            anomalies.add(
                SyncAnomaly.Kind.MASS_REMOVAL_BLOCKED, "netbox-devices",
                f"{len(present_before)} équipements absents de la réponse NetBox n'ont pas été "
                "archivés (réponse incomplète ou disparition supérieure au seuil autorisé).",
                severity=SyncAnomaly.Severity.ERROR,
            )

    _detect_duplicates(anomalies)

    stats.details = {
        "sites_recus": len(sites),
        "equipements_recus": len(devices),
        "doublons_pagination": duplicates,
        "liens_pagination_externes_ignores": client.foreign_next_links,
        "archives": archived,
        "reponse_complete": complete,
        "references": {k: dict(v) for k, v in upserter.counts.items()},
    }
    return stats


def _detect_duplicates(anomalies):
    present = Device.objects.filter(netbox_id__isnull=False, in_netbox=True)
    by_name, by_ip = defaultdict(list), defaultdict(list)
    for netbox_id, normalized, primary_ip, name in present.values_list(
        "netbox_id", "normalized_name", "primary_ip", "name"
    ):
        if normalized:
            by_name[normalized].append((netbox_id, name))
        if primary_ip:
            by_ip[primary_ip].append(netbox_id)
    for normalized, entries in by_name.items():
        if len(entries) > 1:
            ids = ", ".join(f"#{i}" for i, _ in sorted(entries))
            anomalies.add(
                SyncAnomaly.Kind.DUPLICATE_NAME, normalized,
                f"Nom « {entries[0][1]} » porté par {len(entries)} équipements NetBox ({ids}).",
            )
    for ip, ids in by_ip.items():
        if len(ids) > 1:
            anomalies.add(
                SyncAnomaly.Kind.DUPLICATE_IP, ip,
                f"IP principale {ip} portée par {len(ids)} équipements NetBox "
                f"({', '.join(f'#{i}' for i in sorted(ids))}).",
            )


STAGE = Source.NETBOX
