"""Jeu de données de démonstration, fictif et reproductible.

Toutes les valeurs sont synthétiques : noms inventés, adresses IP
réservées à la documentation (RFC 5737 : 192.0.2.0/24, 203.0.113.0/24,
198.51.100.0/24), contenus de configuration générés. Aucune donnée réelle.

Scénarios (calqués sur la volumétrie observée, sans données réelles) :
- 227 équipements NetBox, 73 sites, 6 régions, 4 constructeurs, 8 modèles ;
- 39 équipements avec IP principale, 188 sans ;
- un nom porté par deux équipements (départagé par l'IP) ;
- 39 nœuds Oxidized : 37 succès, 2 échecs no_connection ;
  dont 1 association par nom normalisé, 1 par nom et IP, 1 par IP seule
  (validation manuelle), 1 nœud absent de NetBox ;
- 39 fichiers Git à la racine : 37 correspondent à Oxidized, 2 historiques
  orphelins ; les 2 nœuds en échec n'ont pas de fichier ;
- 290 commits sur environ six mois, dont un commit initial multi-fichiers,
  des commits multi-fichiers, 3 renommages et 1 suppression.
"""

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

DEMO_SEED = 20261218
DEFAULT_ANCHOR = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)

NETBOX_HOST = "netbox.demo.invalid"
OXIDIZED_HOST = "oxidized.demo.invalid"
NETBOX_URL = f"http://{NETBOX_HOST}"
OXIDIZED_URL = f"http://{OXIDIZED_HOST}"
DEMO_TOKEN = "demo-token-not-a-secret"
# Valeur témoin placée dans `vars` : elle ne doit jamais atteindre la base.
VARS_CANARY = "DEMO-VARS-CANARY-ne-jamais-stocker"

TOTAL_COMMITS = 290
# Générateur secondaire : enrichit les contenus (clients, débits, états
# d'interface, syntaxes de secrets) sans modifier la séquence du générateur
# principal, donc sans changer la volumétrie ni les scénarios ci-dessus.
EXTRA_SEED = DEMO_SEED + 7
DEMO_CLIENTS = ["CLIENT-ALPHA-MINES", "CLIENT-BETA-BANQUE", "CLIENT-GAMMA-HOPITAL", "CLIENT-DELTA-ONG",
                "CLIENT-EPSILON-TELECOM", "CLIENT-ZETA-ENERGIE", "CLIENT-ETA-UNIVERSITE", "CLIENT-THETA-PORT"]
BANDWIDTHS = [10000, 20000, 50000, 100000, 200000, 500000, 1000000]

REGIONS = [
    (1, "ATL", "Région Atlas"),
    (2, "BOR", "Région Boréale"),
    (3, "COB", "Région Cobalt"),
    (4, "DEL", "Région Delta"),
    (5, "EME", "Région Émeraude"),
    (6, "FJO", "Région Fjord"),
]
SITES_PER_REGION = [13, 12, 12, 12, 12, 12]

MANUFACTURERS = [
    (1, "Acme Networks", "acme-networks", "ios", "AcmeOS"),
    (2, "Globex Systems", "globex-systems", "junos", "GlobexOS"),
    (3, "Initech Routing", "initech-routing", "routeros", "InitOS"),
    (4, "Umbrella Optical", "umbrella-optical", "fortios", "UmbraOS"),
]
DEVICE_TYPES = [
    (1, 1, "AX-2400", "router"),
    (2, 1, "AX-48S", "switch"),
    (3, 2, "GX-R900", "router"),
    (4, 2, "GX-S24", "switch"),
    (5, 3, "IR-7000", "router"),
    (6, 3, "IR-1100", "switch"),
    (7, 4, "UO-F50", "firewall"),
    (8, 4, "UO-W10", "wireless"),
]
ROLES = {
    "router": (1, "Routeur", "routeur", "rtr"),
    "switch": (2, "Commutateur", "commutateur", "sw"),
    "firewall": (3, "Pare-feu", "pare-feu", "fw"),
    "wireless": (4, "Borne Wi-Fi", "borne-wifi", "ap"),
}
STATUSES = [("active", "Active")] * 12 + [("planned", "Planned"), ("offline", "Offline"),
                                          ("inventory", "Inventory")]


@dataclass
class DemoCommit:
    timestamp: int
    message: str
    # Opérations : ("M", chemin, contenu) | ("D", chemin) | ("R", ancien, nouveau)
    operations: list = field(default_factory=list)


@dataclass
class DemoDataset:
    anchor: datetime
    sites: list
    devices: list
    nodes: list
    commits: list
    scenario: dict


def _iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def _oxidized_time(moment):
    return moment.strftime("%Y-%m-%d %H:%M:%S UTC")


def _nested(id_, name, slug, kind):
    return {"id": id_, "url": f"{NETBOX_URL}/api/{kind}/{id_}/", "display": name,
            "name": name, "slug": slug}


def _build_netbox(rng, anchor):
    regions = {rid: _nested(rid, name, code.lower(), "dcim/regions") for rid, code, name in REGIONS}
    sites = []
    for (rid, code, _), count in zip(REGIONS, SITES_PER_REGION):
        for n in range(1, count + 1):
            sid = len(sites) + 1
            sites.append({
                "id": sid, "url": f"{NETBOX_URL}/api/dcim/sites/{sid}/",
                "display": f"SITE-{code}-{n:02d}", "name": f"SITE-{code}-{n:02d}",
                "slug": f"site-{code.lower()}-{n:02d}", "short": f"{code.lower()}{n:02d}",
                "status": {"value": "active", "label": "Active"},
                "region": regions[rid],
            })

    manufacturers = {m[0]: _nested(m[0], m[1], m[2], "dcim/manufacturers") for m in MANUFACTURERS}
    devices = []
    for index, site in enumerate(sites):
        count = 3 + (1 if index < 8 else 0)  # 73 x 3 + 8 = 227
        for k in range(1, count + 1):
            type_id, mfr_id, model, role_key = DEVICE_TYPES[rng.randrange(len(DEVICE_TYPES))]
            role_id, role_name, role_slug, prefix = ROLES[role_key]
            device_id = 1001 + len(devices)
            status_value, status_label = rng.choice(STATUSES)
            mfr = MANUFACTURERS[mfr_id - 1]
            name = f"{prefix}-{site['short']}-{k:02d}"
            devices.append({
                "id": device_id,
                "url": f"{NETBOX_URL}/api/dcim/devices/{device_id}/",
                "display": name,
                "name": name,
                "device_type": {
                    "id": type_id, "url": f"{NETBOX_URL}/api/dcim/device-types/{type_id}/",
                    "display": model, "manufacturer": manufacturers[mfr_id],
                    "model": model, "slug": model.lower(),
                },
                "role": _nested(role_id, role_name, role_slug, "dcim/device-roles"),
                "platform": (_nested(mfr_id, f"{mfr[4]} 15", f"{mfr[2]}-os", "dcim/platforms")
                             if rng.random() < 0.7 else None),
                "serial": f"DEMO{device_id:06d}" if rng.random() < 0.8 else "",
                "site": {k2: site[k2] for k2 in ("id", "url", "display", "name", "slug")},
                "primary_ip": None, "primary_ip4": None, "primary_ip6": None,
                "status": {"value": status_value, "label": status_label},
                "last_updated": _iso(anchor - timedelta(days=rng.randint(1, 300),
                                                         seconds=rng.randint(0, 86399))),
                # Champ volumineux normalement exclu par le connecteur.
                "config_context": {"demo": True},
                "_role_key": role_key,
                "_oxidized_model": mfr[3],
            })
    for site in sites:
        site.pop("short")
    return sites, devices


def _client(extra):
    name = extra.choice(DEMO_CLIENTS)
    return f"{name} REF-C{extra.randint(10000, 99999)}"


def _initial_config(rng, hostname, ip, extra=None):
    extra = extra or random.Random(EXTRA_SEED)
    lines = [
        "! Configuration de démonstration : contenu entièrement synthétique",
        f"hostname {hostname}",
        "!",
        "enable secret 5 $1$DEMO$NotARealHashDemoOnly0",
        "snmp-server community DEMO-NOT-A-SECRET ro",
        "username demo privilege 15 secret 0 DEMO-NOT-A-SECRET",
        "tacacs-server host 192.0.2.49 key 7 DEMO-NOT-A-SECRET",
        "!",
        "interface Loopback0",
        f" ip address {ip} 255.255.255.255",
    ]
    for port in range(rng.randint(3, 8)):
        lines += [
            f"interface GigabitEthernet0/{port}",
            f" description LIEN-DEMO-{rng.randint(100, 999)}",
            f" ip address 198.51.100.{rng.randint(1, 254)} 255.255.255.252",
            f" bandwidth {extra.choice(BANDWIDTHS)}",
        ]
    for sub in range(extra.randint(1, 3)):
        vlan = extra.randint(100, 399)
        lines += [
            f"interface GigabitEthernet0/9.{vlan}",
            f" description {_client(extra)}",
            f" encapsulation dot1Q {vlan}",
            f" bandwidth {extra.choice(BANDWIDTHS)}",
        ]
    for vlan in sorted(rng.sample(range(10, 400), rng.randint(2, 5))):
        lines += [f"vlan {vlan}", f" name VLAN-DEMO-{vlan}"]
    lines += [
        "ip access-list extended DEMO-ACL",
        " permit ip 192.0.2.0 0.0.0.255 any",
        "ntp server 192.0.2.123",
        "logging host 198.51.100.50",
        "end",
    ]
    return lines


def _mutate(rng, lines):
    """Modification synthétique : lignes ajoutées et/ou supprimées."""
    operation = rng.randrange(5)
    if operation == 0:
        candidates = [i for i, line in enumerate(lines) if line.startswith(" description ")]
        if candidates:
            lines[rng.choice(candidates)] = f" description LIEN-DEMO-{rng.randint(1000, 9999)}"
            return
    if operation == 1:
        vlan = rng.randint(400, 3999)
        position = max(1, len(lines) - 6)
        lines[position:position] = [f"vlan {vlan}", f" name VLAN-DEMO-{vlan}", " state active"]
        return
    if operation == 2:
        candidates = [i for i, line in enumerate(lines) if line.startswith("vlan ")]
        if len(candidates) > 1:
            start = rng.choice(candidates)
            end = start + 1
            while end < len(lines) and lines[end].startswith(" "):
                end += 1
            del lines[start:end]
            return
    if operation == 3:
        candidates = [i for i, line in enumerate(lines) if line.startswith(" permit ip 203.0.113.")]
        if candidates:
            del lines[rng.choice(candidates)]
            return
    position = next((i + 1 for i, line in enumerate(lines) if line.startswith("ip access-list")), 1)
    lines.insert(position, f" permit ip 203.0.113.{rng.randint(1, 254)} 0.0.0.0 any")


def _mutate_extra(extra, lines):
    """Changements typiques d'exploitation : débit, état d'interface, client, VLAN."""
    interfaces = [i for i, line in enumerate(lines) if line.startswith("interface GigabitEthernet")]
    operation = extra.randrange(5)
    if operation == 0:  # modification de débit
        candidates = [i for i, line in enumerate(lines) if line.startswith(" bandwidth ")]
        if candidates:
            lines[extra.choice(candidates)] = f" bandwidth {extra.choice(BANDWIDTHS)}"
            return
    if operation == 1 and interfaces:  # mise hors service / remise en service
        start = extra.choice(interfaces)
        end = start + 1
        while end < len(lines) and lines[end].startswith(" "):
            end += 1
        block = lines[start + 1:end]
        if " shutdown" in block:
            del lines[start + 1 + block.index(" shutdown")]
        else:
            lines.insert(end, " shutdown")
        return
    if operation == 2:  # nouveau service client (sous-interface)
        vlan = extra.randint(400, 3999)
        position = interfaces[-1] + 1 if interfaces else 1
        while position < len(lines) and lines[position].startswith(" "):
            position += 1
        lines[position:position] = [f"interface GigabitEthernet0/9.{vlan}", f" description {_client(extra)}",
                                    f" encapsulation dot1Q {vlan}", f" bandwidth {extra.choice(BANDWIDTHS)}"]
        return
    if operation == 3:  # changement de description
        candidates = [i for i, line in enumerate(lines) if line.startswith(" description ")]
        if candidates:
            lines[extra.choice(candidates)] = f" description {_client(extra)}"
            return
    candidates = [i for i, line in enumerate(lines) if line.startswith(" name VLAN-DEMO-")]
    if candidates:  # renommage de VLAN
        lines[extra.choice(candidates)] = f" name VLAN-DEMO-{extra.choice(['DATA', 'VOIX', 'GESTION', 'CLIENT'])}"


def _build_history(rng, anchor, files, removable, orphans, renames, legacy):
    """Plan des 290 commits.

    files : {chemin initial: (nom d'hôte, ip)} ; renames : [(ancien, nouveau)].
    """
    start = anchor - timedelta(days=180)
    extra = random.Random(EXTRA_SEED)
    contents = {path: _initial_config(rng, host, ip, extra) for path, (host, ip) in files.items()}
    order = sorted(contents)
    rng.shuffle(order)
    commits = []

    def add_commit(moment, message, operations):
        commits.append(DemoCommit(int(moment.timestamp()), message, operations))

    initial, later = order[:20], order[20:]
    add_commit(start, "Import initial des configurations",
               [("M", p, "\n".join(contents[p]) + "\n") for p in sorted(initial)])
    for i, path in enumerate(later, start=1):
        add_commit(start + timedelta(days=i, minutes=rng.randint(0, 600)), f"update {path}",
                   [("M", path, "\n".join(contents[path]) + "\n")])

    present = set(order)
    special_events = 1 + len(renames)  # suppression + renommages
    events = TOTAL_COMMITS - len(commits)
    modifications = events - special_events
    rename_slots = {int(events * f): pair for f, pair in zip((0.22, 0.48, 0.74), renames)}
    delete_slot = int(events * 0.37)
    spacing = timedelta(days=158) / events
    cutoff_orphans = start + timedelta(days=90)
    done_mods = 0

    for slot in range(events):
        moment = start + timedelta(days=21) + spacing * slot + timedelta(
            minutes=rng.randint(0, int(spacing.total_seconds() / 120)))
        if slot == events - 1 and not legacy:
            moment = anchor - timedelta(hours=9)
        if slot in rename_slots:
            old, new = rename_slots[slot]
            present.discard(old)
            present.add(new)
            contents[new] = contents.pop(old)
            add_commit(moment, f"rename {old} -> {new}", [("R", old, new)])
            continue
        if slot == delete_slot:
            for path in removable:
                present.discard(path)
                add_commit(moment, f"remove {path}", [("D", path)])
            continue
        done_mods += 1
        allowed = sorted(p for p in present if moment < cutoff_orphans or p not in orphans)
        count = 1 if rng.random() < 0.85 else rng.randint(2, 3)
        operations = []
        for path in rng.sample(allowed, count):
            for _ in range(rng.randint(1, 3)):
                _mutate(rng, contents[path])
            if extra.random() < 0.6:
                _mutate_extra(extra, contents[path])
            operations.append(("M", path, "\n".join(contents[path]) + "\n"))
        names = ", ".join(op[1] for op in operations)
        add_commit(moment, f"update {names}", operations)

    assert done_mods == modifications and len(commits) == TOTAL_COMMITS
    return commits, sorted(present)


def build_dataset(anchor=DEFAULT_ANCHOR, *, legacy=False):
    rng = random.Random(DEMO_SEED)
    sites, devices = _build_netbox(rng, anchor)

    with_ip = sorted(rng.sample(range(len(devices)), 39))
    ip_devices = [devices[i] for i in with_ip]
    for n, device in enumerate(ip_devices):
        address = {"id": 5001 + n, "url": f"{NETBOX_URL}/api/ipam/ip-addresses/{5001 + n}/",
                   "display": f"192.0.2.{10 + n}/24", "address": f"192.0.2.{10 + n}/24",
                   "family": {"value": 4, "label": "IPv4"}}
        device["primary_ip"] = address
        device["primary_ip4"] = dict(address)
        device["status"] = {"value": "active", "label": "Active"}

    def ip_of(device):
        return device["primary_ip"]["address"].split("/")[0]

    # Nom en doublon : un équipement sans IP d'un autre site reçoit le nom
    # d'un équipement supervisé.
    dup_source = ip_devices[36]
    dup_target = next(d for d in devices if d["primary_ip"] is None
                      and d["site"]["id"] != dup_source["site"]["id"])
    dup_target["name"] = dup_target["display"] = dup_source["name"]

    failing = {ip_devices[3]["id"], ip_devices[17]["id"]}
    renamed = {ip_devices[i]["id"] for i in (5, 11, 23)}

    nodes, files, renames = [], {}, []
    for n, device in enumerate(ip_devices[:38]):
        if n == 35:
            node_name = device["name"].upper()  # association par nom normalisé
        elif n == 37:
            node_name = f"{device['site']['slug'][5:]}-gw-ancien"  # IP seule
        else:
            node_name = device["name"]
        nodes.append({"name": node_name, "ip": ip_of(device), "model": device["_oxidized_model"],
                      "failing": device["id"] in failing})
        if device["id"] in failing:
            continue
        if device["id"] in renamed:
            prefix, site_short, k = node_name.split("-")
            old = f"{site_short}-{prefix}-{k}"
            files[old] = (old, ip_of(device))
            renames.append((old, node_name))
        else:
            files[node_name] = (node_name, ip_of(device))

    nodes.append({"name": "lab-sandbox-01", "ip": "203.0.113.250", "model": "ios", "failing": False})
    files["lab-sandbox-01"] = ("lab-sandbox-01", "203.0.113.250")
    orphans = ["rtr-retired-01", "sw-retired-02"]
    for path, ip in zip(orphans, ("203.0.113.201", "203.0.113.202")):
        files[path] = (path, ip)
    removable = ["fw-temp-99"]
    files["fw-temp-99"] = ("fw-temp-99", "203.0.113.203")

    oxidized_nodes = []
    for node in nodes:
        end_offset = timedelta(minutes=rng.randint(1, 55), seconds=rng.randint(0, 59))
        duration = round(rng.uniform(20, 60) if node["failing"] else rng.uniform(2, 15), 6)
        started = anchor - end_offset
        ended = started + timedelta(seconds=duration)
        status = "no_connection" if node["failing"] else "success"
        oxidized_nodes.append({
            "name": node["name"], "full_name": node["name"], "ip": node["ip"],
            "group": None, "model": node["model"],
            "last": {"start": _oxidized_time(started), "end": _oxidized_time(ended),
                     "status": status, "time": duration},
            "vars": {"enable": VARS_CANARY, "ssh_password": VARS_CANARY},
            "mtime": "unknown", "status": status, "time": _oxidized_time(ended),
        })

    commits, final_files = _build_history(rng, anchor, files, removable, orphans, renames, legacy)

    for device in devices:
        device.pop("_role_key")
        device.pop("_oxidized_model")

    scenario = {
        "duplicate_name": dup_source["name"],
        "duplicate_ids": sorted([dup_source["id"], dup_target["id"]]),
        "normalized_node": nodes[35]["name"],
        "ip_only_node": nodes[37]["name"],
        "unmonitored_with_ip": ip_devices[38]["name"],
        "unreferenced_node": "lab-sandbox-01",
        "failing_nodes": [n["name"] for n in nodes if n["failing"]],
        "renames": renames,
        "orphans": orphans,
        "deleted": removable,
        "final_files": final_files,
    }
    return DemoDataset(anchor, sites, devices, oxidized_nodes, commits, scenario)
