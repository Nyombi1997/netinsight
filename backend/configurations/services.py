"""Services clients lus dans une configuration DÉJÀ MASQUÉE.

Trois étapes, sans Django ni base de données :
1. read_services() : regroupe les directives par port et unité, puis
   interprète la description, l'état, le VLAN et la limite de débit ;
2. checks() : contrôles de cohérence d'un service ;
3. compare_services() : changements de services entre deux versions.

Syntaxes : Junos (hiérarchique et « set »), Cisco IOS / IOS-XE / IOS-XR
(sous-interfaces, « service instance ») et Huawei VRP. La hiérarchie est
déduite de l'indentation, car le masquage peut retirer une accolade.

Description structurée attendue :
    {NOM DU CLIENT |cid=LCD00001234|Mbps=20|loc=SITE|note=DIA}
Une description libre est conservée, avec un contrôle « non structurée ».
Une valeur absente ou ambiguë reste inconnue : rien n'est deviné.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

I = re.IGNORECASE
PORT_LEVEL = ""           # directive posée sur le port, hors unité
TOLERANCE = 0.10          # écart admis entre débit vendu et limite

CID = re.compile(r"\b(?:LCD|LUK)[ _-]?0*(\d{3,})\b", I)
# Une description libre contenant l'un de ces mots relève de l'infrastructure.
INFRASTRUCTURE = re.compile(
    r"(?<![a-z])(?:core|trunk|link[ _-]to|uplink|backbone|mgmt|mgnt|management|loopback|radwin|"
    r"test|free|unused|libre|lien|liaison|reserve[de]?|r[ée]serv[ée]e?)(?![a-z])", I)
SPEED_IN_NAME = re.compile(
    r"(?<![\d.,])(\d+(?:[.,]\d+)?)[ _-]?([gmk])(?:b(?:it)?(?:ps?|/s)?|eg|ig)?(?![a-z])", I)
UNIT_FACTOR = {"g": 1000, "m": 1, "k": 0.001}

INTERFACE = re.compile(r"interface (\S+(?: \d\S*)?)", I)
INSTANCE = re.compile(r"service instance (\d+)", I)
JUNOS_SET = re.compile(r"(set|deactivate) interfaces (\S+)(?: unit (\d+))?(?: (.+))?$")
VLAN = re.compile(
    r"(?:vlan-id|encapsulation dot1q|dot1q termination vid|switchport access vlan|port default vlan) (\d+)"
    r"|vlan-tags .*?outer (?:0x[0-9a-f]+[.:])?(\d+)", I)
JUNOS_LIMIT = re.compile(r"\b(filter|(?:layer2-)?policer) (input|output)(?:-policer)? ([^\s\[{]+)$")
CISCO_LIMIT = re.compile(r"service-policy (input|output) (\S+)", I)
HUAWEI_LIMIT = re.compile(r"qos (?:lr|car) (inbound|outbound) (?:cir (\d+)|(\S+))", I)
JUNOS_POLICER = re.compile(r"firewall (?:family \S+ )?policer (\S+) if-exceeding bandwidth-limit (\d+)([kmg]?)$")
JUNOS_FILTER = re.compile(r"firewall (?:family \S+ )?filter (\S+)(?: .*?\bthen policer (\S+)$)?")
POLICY_MAP = re.compile(r"policy-map (?:type \S+ )?(\S+)", I)
POLICE = re.compile(r"\b(?:police(?: rate| cir)?|shape average) (\d+)(?: ([kmg])?bps)?(?= |$)", I)
HUAWEI_CAR = re.compile(r"qos car (\S+) cir (\d+)", I)


@dataclass
class Service:
    port: str
    unit: str = PORT_LEVEL
    name: str = ""
    reference: str = ""       # CID tel qu'écrit dans la description
    cid: str = ""             # partie numérique, pour les rapprochements
    sold: float = None        # Mbps décrits
    site: str = ""
    kind: str = ""
    vlan: str = ""
    limit_in: float = None    # Mbps
    limit_out: float = None
    limit_set: bool = False   # limite présente, même si son débit est illisible
    active: bool = True
    structured: bool = False
    line: int = 0             # ligne de la description

    @property
    def limits(self):
        return [x for x in (self.limit_in, self.limit_out) if x is not None]

    @property
    def limit(self):
        return max(self.limits, default=None)

    @property
    def location(self):
        return f"{self.port} · {self.unit}" if self.unit else self.port

    @property
    def sold_label(self):
        return speed(self.sold) if self.sold is not None else ""

    @property
    def limit_label(self):
        if not self.limits:
            return "Débit illisible" if self.limit_set else ""
        if self.limit_in is None or self.limit_out is None:
            return f"{speed(self.limit)} ({'entrée' if self.limit_in is not None else 'sortie'} seule)"
        if self.limit_in == self.limit_out:
            return speed(self.limit)
        return f"{speed(self.limit_in)} entrée, {speed(self.limit_out)} sortie"


@dataclass
class _Entry:
    port: str
    unit: str
    description: str = ""
    line: int = 0
    off: bool = False
    vlan: str = ""
    limits: list = field(default_factory=list)   # (sens, nature, valeur)


def speed(mbps):
    value, unit = (mbps / 1000, "Gbps") if mbps >= 1000 else (mbps, "Mbps")
    return f"{value:.3f}".rstrip("0").rstrip(".").replace(".", ",") + f" {unit}"


def _number(text):
    match = re.match(r"\s*(\d+(?:[.,]\d+)?)", text)
    return float(match.group(1).replace(",", ".")) if match else None


def _speed_in_name(name):
    match = SPEED_IN_NAME.search(name)
    return float(match.group(1).replace(",", ".")) * UNIT_FACTOR[match.group(2).lower()] if match else None


def _strip_junos(text):
    text = re.sub(r"\s*## SECRET-DATA$", "", text)
    return text.rstrip("{; ").strip()


def _statements(lines):
    """(numéro, directives parentes, directive, inactive), selon l'indentation."""
    stack = []   # (indentation, texte, inactive)
    for number, raw in enumerate(lines, start=1):
        text = raw.strip()
        if not text:
            continue
        indent = len(raw) - len(raw.lstrip())
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if text[0] in "!#}" or text.startswith("/*"):
            continue
        inactive = text.startswith("inactive: ")
        if inactive:
            text = text[10:]
        text = text if text.lower().startswith("description ") else _strip_junos(text)
        parents = [item[1] for item in stack]
        yield number, parents, text, inactive or any(item[2] for item in stack)
        stack.append((indent, text, inactive))


def _apply(entry, statement, number):
    match = re.match(r"description (.*)", statement, I)
    if match:
        entry.description = match.group(1).rstrip().rstrip(";").strip().strip('"')
        entry.line = number
        return
    if statement in ("disable", "shutdown"):
        entry.off = True
        return
    match = VLAN.match(statement)
    if match:
        entry.vlan = match.group(1) or match.group(2)
        return
    match = JUNOS_LIMIT.search(statement)
    if match:
        kind = "filter" if match.group(1) == "filter" else "policer"
        entry.limits.append((match.group(2), kind, match.group(3)))
        return
    match = CISCO_LIMIT.match(statement)
    if match:
        entry.limits.append((match.group(1).lower(), "policy", match.group(2)))
        return
    match = HUAWEI_LIMIT.match(statement)
    if match:
        side = "input" if match.group(1).lower() == "inbound" else "output"
        entry.limits.append((side, "kbps", int(match.group(2))) if match.group(2) else (side, "car", match.group(3)))


def _collect(lines):
    entries, policers, filters = {}, {}, {}

    def entry(port, unit=PORT_LEVEL):
        return entries.setdefault((port, unit), _Entry(port, unit))

    def rate(name, value):
        policers.setdefault(name, set()).add(value)

    def firewall(full):
        match = JUNOS_POLICER.match(full)
        if match:
            rate(match.group(1), int(match.group(2)) * UNIT_FACTOR.get(match.group(3), 0.000001))
            return
        match = JUNOS_FILTER.match(full)
        if match:
            used = filters.setdefault(match.group(1), set())
            if match.group(2):
                used.add(match.group(2))

    for number, parents, text, inactive in _statements(lines):
        root = parents[0] if parents else text
        # Junos « set » : chaque ligne est autonome.
        if not parents and text.startswith(("set ", "deactivate ")):
            match = JUNOS_SET.match(text)
            if match:
                verb, port, unit, rest = match.groups()
                target = entry(port, unit or PORT_LEVEL)
                if verb == "set":
                    _apply(target, rest or "", number)
                elif not rest:
                    target.off = True
            elif text.startswith("set firewall "):
                firewall(text[4:])
            continue
        # Junos hiérarchique.
        if root == "interfaces":
            path = [*parents[1:], text]
            if not parents or path[0].startswith("interface-range"):
                continue
            unit = re.fullmatch(r"unit (\d+)", path[1]) if len(path) > 1 else None
            target = entry(path[0], unit.group(1) if unit else PORT_LEVEL)
            if len(path) == (2 if unit else 1):
                target.off = target.off or inactive
            elif not inactive or target.off:
                _apply(target, " ".join(path[2 if unit else 1:]), number)
            continue
        if root == "firewall":
            if not inactive:
                firewall(" ".join([*parents, text]))
            continue
        # Cisco et Huawei.
        match = INTERFACE.match(root)
        if match:
            port, dot, unit = match.group(1).partition(".")
            target = entry(port, unit if dot else PORT_LEVEL)
            if not parents:
                continue
            instance = INSTANCE.match(parents[1] if len(parents) > 1 else text)
            if instance:
                target = entry(port, instance.group(1))
                if len(parents) == 1:
                    continue
            _apply(target, text, number)
            continue
        match = POLICY_MAP.match(root)
        if match and parents:
            found = POLICE.search(text)
            if found:
                rate(match.group(1), int(found.group(1)) * UNIT_FACTOR.get((found.group(2) or "").lower(), 0.000001))
            continue
        match = HUAWEI_CAR.match(text) if not parents else None
        if match:
            rate(match.group(1), int(match.group(2)) / 1000)
    return entries, policers, filters


def _resolve_limits(entry, policers, filters):
    """(entrée, sortie, limite présente). La définition prime sur le nom."""
    sides, present = {}, False
    for side, kind, value in entry.limits:
        if kind == "kbps":
            rates = {value / 1000}
        else:
            names = {value}
            if kind == "filter" and value in filters:
                names = filters[value]
                if not names and _speed_in_name(value) is None:
                    continue   # filtre de sécurité : ce n'est pas une limite de débit
                names = names or {value}
            rates = set().union(*(policers.get(name, set()) for name in names))
            if not rates:
                rates = {_speed_in_name(name) for name in (*names, value)} - {None}
        present = True
        if len(rates) == 1:   # plusieurs classes ou débits : ambigu
            sides[side] = rates.pop()
    return sides.get("input"), sides.get("output"), present


def _describe(entry):
    """Service décrit, ou None si la description relève de l'infrastructure."""
    service = Service(entry.port, entry.unit, vlan=entry.vlan, line=entry.line)
    category = ""
    parts = [p.strip() for p in entry.description.strip('{}" ').split("|")]
    for part in parts:
        match = re.match(r"(cid|mbps|gbps|loc|note|client|cat)\s*=(?!>)\s*(.*)", part, I)
        if not match:
            # Les autres clés sont ignorées ; « A <=> B » reste un nom.
            if not service.name and not re.match(r"\w+\s*=(?!>)", part):
                service.name = part
            continue
        service.structured = True
        key, value = match.group(1).lower(), match.group(2).strip()
        if key == "cid":
            service.reference = value
        elif key == "mbps":
            service.sold = _number(value) or None
        elif key == "gbps":
            service.sold = (_number(value) or 0) * 1000 or None
        elif key == "loc":
            service.site = value
        elif key == "note":
            service.kind = value
        elif key == "client":
            service.name = value
        else:
            category = value
    cid = CID.search(service.reference or entry.description)
    if cid:
        service.cid = cid.group(1)
        service.reference = service.reference or cid.group(0)
        return service
    if category or not service.name or INFRASTRUCTURE.search(service.name):
        return None
    return service


def read_services(lines):
    """Services clients d'une configuration masquée, dans l'ordre du fichier."""
    entries, policers, filters = _collect(lines)
    services = {}
    for key, entry in entries.items():
        service = _describe(entry) if entry.description else None
        if service is None:
            continue
        port = entries.get((entry.port, PORT_LEVEL))
        service.active = not (entry.off or (port is not None and port.off))
        service.limit_in, service.limit_out, service.limit_set = _resolve_limits(entry, policers, filters)
        services[key] = service
    # Description recopiée sur le port et sur une unité : un seul service.
    for (port, unit), service in list(services.items()):
        parent = services.get((port, PORT_LEVEL)) if unit else None
        if parent and parent.name.lower() == service.name.lower() and parent.cid in ("", service.cid):
            if not service.limit_set:
                service.limit_in, service.limit_out, service.limit_set = (
                    parent.limit_in, parent.limit_out, parent.limit_set)
            del services[port, PORT_LEVEL]
    return sorted(services.values(), key=lambda s: s.line)


# --- Contrôles ------------------------------------------------------------------

CHECKS = {
    "description": "Description non structurée",
    "cid": "CID absent ou invalide",
    "doublon": "CID utilisé plusieurs fois",
    "debit": "Débit vendu absent",
    "limite": "Aucune limite trouvée",
    "illisible": "Limite au débit illisible",
    "superieure": "Limite supérieure au débit vendu",
    "inferieure": "Limite inférieure au débit vendu",
    "type": "Type de service absent",
    "site": "Site absent",
}


def cid_counts(services):
    return Counter(s.cid for s in services if s.cid)


def checks(service, counts=None):
    """Clés de CHECKS à vérifier. Un service désactivé n'est pas contrôlé."""
    if not service.active:
        return []
    found = []
    if not service.structured:
        # Un seul constat : les champs manquants en découlent.
        found.append("description")
    if service.structured and not service.cid:
        found.append("cid")
    if service.cid and (counts or {}).get(service.cid, 0) > 1:
        found.append("doublon")
    if service.structured and service.sold is None:
        found.append("debit")
    if not service.limit_set:
        found.append("limite")
    elif not service.limits:
        found.append("illisible")
    elif service.sold is not None:
        if max(service.limits) > service.sold * (1 + TOLERANCE):
            found.append("superieure")
        if min(service.limits) < service.sold * (1 - TOLERANCE):
            found.append("inferieure")
    if service.structured and not service.kind:
        found.append("type")
    if service.structured and not service.site:
        found.append("site")
    return found


# --- Comparaison de deux versions ---------------------------------------------------

@dataclass
class ServiceChange:
    label: str
    service: Service
    before: str = ""
    after: str = ""
    checks: list = field(default_factory=list)


def _limit(service):
    return service.limit_label or "Aucune"


def _field_changes(old, new):
    rows = []

    def add(label, before, after):
        if before != after:
            rows.append(ServiceChange(label, new, before or "Absent", after or "Absent"))

    if old.active != new.active:
        rows.append(ServiceChange("Service réactivé" if new.active else "Service désactivé", new,
                                  "Actif" if old.active else "Désactivé", "Actif" if new.active else "Désactivé"))
    add("Emplacement modifié", old.location, new.location)
    if old.name.lower() != new.name.lower():
        add("Nom modifié", old.name, new.name)
    add("CID modifié", old.reference, new.reference)
    add("Débit vendu modifié", old.sold_label, new.sold_label)
    if _limit(old) != _limit(new):
        rows.append(ServiceChange("Limite modifiée", new, _limit(old), _limit(new)))
    add("VLAN modifié", old.vlan, new.vlan)
    # Contrôles de débit rappelés une seule fois, sur la première ligne concernée.
    for row in rows:
        if row.label in ("Débit vendu modifié", "Limite modifiée"):
            row.checks = [CHECKS[c] for c in checks(new) if c in ("limite", "illisible", "superieure", "inferieure")]
            break
    return rows


def _same_client(old, new):
    if old.cid and new.cid and old.cid == new.cid:
        return True
    return old.name.lower() == new.name.lower()


def compare_services(old_lines, new_lines):
    old = {(s.port, s.unit): s for s in read_services(old_lines)}
    new = {(s.port, s.unit): s for s in read_services(new_lines)}
    counts = cid_counts(s for s in new.values() if s.active)
    pairs = [(old[key], new[key]) for key in new if key in old and _same_client(old[key], new[key])]
    kept_old = {id(a) for a, _ in pairs}
    kept_new = {id(b) for _, b in pairs}
    gone = [s for s in old.values() if id(s) not in kept_old]
    fresh = [s for s in new.values() if id(s) not in kept_new]
    # Service déplacé : même CID, présent une seule fois de chaque côté.
    old_cids, new_cids = cid_counts(gone), cid_counts(fresh)
    by_cid = {s.cid: s for s in gone if s.cid and old_cids[s.cid] == 1}
    for service in list(fresh):
        previous = by_cid.get(service.cid) if service.cid and new_cids[service.cid] == 1 else None
        if previous is not None:
            pairs.append((previous, service))
            gone.remove(previous)
            fresh.remove(service)
    rows = [ServiceChange("Nouveau service", s, checks=[CHECKS[c] for c in checks(s, counts)]) for s in fresh]
    rows += [ServiceChange("Service retiré", s) for s in gone]
    for before, after in pairs:
        rows += _field_changes(before, after)
    return rows
