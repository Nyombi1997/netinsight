"""Lecture métier des changements Junos et Cisco entre deux versions DÉJÀ MASQUÉES.

Chaque version est réduite à des faits {(domaine, élément, cible): valeur} ;
la comparaison des faits donne les lignes « avant / après ». Une directive
modifiée sans fait associé est comptée dans « Autres », jamais passée
sous silence. Sans Django ni base de données.

Formats interprétés, d'après des exemples réels : Junos hiérarchique et Cisco IOS / IOS-XE.
"""

import re
from collections import Counter
from dataclasses import dataclass

from .services import CISCO_LIMIT, INSTANCE, INTERFACE, JUNOS_LIMIT, POLICE, POLICY_MAP, UNIT_FACTOR, _statements, read_services, speed

HEADER_PREFIX = "## Last commit: "
CISCO_PREFIX = "! Last configuration change at "
NVRAM_PREFIX = "! NVRAM config last updated at "
HEADER = re.compile(r"## Last commit: (\S+) (\S+) (\S+) by (\S+)\s*$")
CISCO_HEADER = re.compile(r"! (?:Last configuration change|NVRAM config last updated) at (\S+) (\S+) \w{3} (\w{3}) +(\d+) (\d{4})(?: by (\S+))?\s*$")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DOMAINS = ("Agents", "Capacités", "Liaisons", "Comptes", "Authentification", "Filtrage", "Matériel", "Système", "Autres")
HARDWARE = re.compile(r"(?:Midplane|Routing Engine|RE|CB|FPC|MIC|PIC|Xcvr|PEM|PSM|PSU|Power Supply|Fan Tray)(?: \d+)?$")
IGP = {"isis": "IS-IS", "ospf": "OSPF", "ospf3": "OSPFv3", "ldp": "LDP", "rsvp": "RSVP", "mpls": "MPLS"}
AAA = {"tacplus-server": "Serveur TACACS+", "radius-server": "Serveur RADIUS"}


@dataclass
class Insight:
    domain: str
    label: str
    target: str
    before: str = ""
    after: str = ""


def _preamble(lines):
    """(position, ligne) des commentaires placés avant la première directive."""
    for index, line in enumerate(lines):
        if line.strip() and line[0] not in "#!":
            return
        yield index, line


def header_index(lines):
    """Position de l'en-tête de l'équipement, précédé au plus de commentaires."""
    return next((i for i, line in _preamble(lines) if line.startswith((HEADER_PREFIX, CISCO_PREFIX))), None)


def without_header(lines):
    """Configuration sans l'en-tête ni la date d'écriture en NVRAM."""
    skipped = {i for i, line in _preamble(lines) if line.startswith((HEADER_PREFIX, CISCO_PREFIX, NVRAM_PREFIX))}
    return [line for i, line in enumerate(lines) if i not in skipped]


def _rate(text):
    match = re.fullmatch(r"(\d+)([kmg]?)", text)
    return speed(int(match.group(1)) * UNIT_FACTOR.get(match.group(2), 0.000001)) if match else text


def _cisco_header(lines, facts):
    found = {}
    for _index, line in _preamble(lines):
        match = CISCO_HEADER.match(line)
        if not match or match.group(3) not in MONTHS:
            continue
        hour, zone, month, day, year, account = match.groups()
        month = MONTHS.index(month) + 1
        saved = line.startswith(NVRAM_PREFIX)
        text = f"{int(day):02}/{month:02}/{year} {hour} {zone}"
        found[saved] = (int(year), month, int(day), hour), zone
        label = "Dernier enregistrement en NVRAM" if saved else "Dernière modification de l'équipement"
        facts["Agents", label, ""] = [f"{account}, {text}" if account else text]
    if len(found) == 2 and found[True][1] == found[False][1]:
        facts["Agents", "Modification enregistrée en NVRAM", ""] = [
            "Oui" if found[True][0] >= found[False][0] else "Non, perdue en cas de redémarrage"]


def _hardware(lines, facts):
    """Tableau « show chassis hardware » recopié en commentaires par Oxidized."""
    stack = []
    for raw in lines:
        if raw.strip() and not raw.startswith("#"):
            return
        body = raw[1:]
        cells = re.split(r"\s{2,}", body.strip())
        if len(cells) < 2 or not HARDWARE.match(cells[0]):
            continue
        indent = len(body) - len(body.lstrip())
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack.append((indent, cells[0]))
        label = "Module optique" if cells[0].startswith("Xcvr") else "Composant"
        facts["Matériel", label, " / ".join(name for _i, name in stack)] = [" · ".join(cells[1:])]


def _fact(path, clients):
    """(domaine, élément, cible, valeur) d'une directive, ou None."""
    root, size = path[0], len(path)
    if root.startswith("version "):
        return "Système", "Version logicielle", "", root[8:]
    if size < 2:
        return None
    if root == "system":
        if path[1].startswith("host-name "):
            return "Système", "Nom d'hôte", "", path[1][10:]
        if path[1].startswith("authentication-order "):
            return "Authentification", "Ordre d'authentification", "", path[1][21:].strip("[] ")
        if path[1] == "login" and size > 2 and path[2].startswith("user "):
            detail = path[3] if size == 4 else ""
            # L'empreinte est masquée : son contenu ne peut pas être comparé.
            return "Comptes", "Compte local", path[2][5:], detail if detail.startswith(("class ", "full-name ")) else ""
        if path[1] in AAA and size > 2:
            detail = path[3] if size > 3 and path[3].startswith(("port ", "source-address ", "timeout ")) else ""
            return "Authentification", AAA[path[1]], path[2], detail
    if root == "interfaces":
        unit = path[2][5:] if size > 2 and path[2].startswith("unit ") else ""
        place = f"{path[1]} · {unit}" if unit else path[1]
        rest = path[3 if unit else 2:]
        if not rest:
            return None
        text = " ".join(rest)
        if len(rest) == 1 and text.startswith("bandwidth "):
            return "Capacités", "Bande passante déclarée", place, _rate(text[10:])
        limit = JUNOS_LIMIT.search(text)
        if limit:
            side = "entrée" if limit.group(2) == "input" else "sortie"
            kind = "Filtre appliqué" if limit.group(1) == "filter" else "Policer appliqué"
            return "Capacités", f"{kind} en {side}", place, limit.group(3)
        aggregate = re.search(r"802\.3ad (\S+)$", text)
        if aggregate:
            return "Liaisons", "Membre d'agrégat", place, aggregate.group(1)
        if (path[1], unit) not in clients:   # les services clients ont leur propre tableau
            if text.startswith("description "):
                return "Liaisons", "Description", place, text[12:].rstrip("; ").strip('"')
            if text == "disable":
                return "Liaisons", "État", place, "Désactivé"
    if root == "firewall":
        joined = " ".join(path)
        match = re.match(r"firewall (?:family \S+ )?policer (\S+) if-exceeding (bandwidth|burst-size)-limit (\S+)$", joined)
        if match:
            if match.group(2) == "bandwidth":
                return "Capacités", "Débit du policer", match.group(1), _rate(match.group(3))
            return "Capacités", "Rafale du policer", match.group(1), match.group(3)
        match = re.match(r"firewall (?:family (\S+) )?filter (\S+) term (\S+) (.+)$", joined)
        # Une directive finale seulement : les blocs « from » et « then » n'apportent rien.
        if match and match.group(4) not in ("from", "then"):
            family = f"{match.group(1)} · " if match.group(1) else ""
            return "Filtrage", "Règle", f"{family}{match.group(2)} · {match.group(3)}", match.group(4)
    if root == "protocols":
        name = path[1]
        area = next((p for p in path[2:] if p.startswith("interface ")), "")
        if name in IGP and area:
            rest = " ".join(path[path.index(area) + 1:])
            metric = re.fullmatch(r"(?:level (\d) )?metric (\d+)", rest)
            if metric:
                level = f" niveau {metric.group(1)}" if metric.group(1) else ""
                return "Liaisons", f"Métrique {IGP[name]}{level}", area[10:], metric.group(2)
            if not rest:
                return "Liaisons", f"Interface {IGP[name]}", area[10:], "Présente"
        if name == "bgp":
            neighbor = next((p for p in path[2:] if p.startswith("neighbor ")), "")
            if neighbor:
                rest = " ".join(path[path.index(neighbor) + 1:])
                if not rest or rest.startswith(("peer-as ", "description ")):
                    group = path[2] if path[2].startswith("group ") else ""
                    return "Liaisons", "Voisin BGP", neighbor[9:], rest or group
        if name == "l2circuit" and size > 3 and path[2].startswith("neighbor ") and path[3].startswith("interface "):
            if size == 4 or path[4].startswith("virtual-circuit-id "):
                return "Liaisons", "Circuit L2", f"{path[2][9:]} · {path[3][10:]}", path[4] if size > 4 else ""
    return None


def _toggle(text):
    """(directive, état) d'une commande Cisco, « no » compris."""
    return (text[3:], "Désactivé") if text.startswith("no ") else (text, "Activé")


def _cisco_interface(path, clients):
    port, dot, unit = INTERFACE.match(path[0]).group(1).partition(".")
    instance = INSTANCE.match(path[1])
    if instance:
        unit, path = instance.group(1), path[1:]
    if len(path) != 2:
        return None
    place, text = f"{port}{' · ' if instance else dot}{unit}", path[1]
    if text.startswith("bandwidth ") and text[10:].isdigit():
        return "Capacités", "Bande passante déclarée", place, speed(int(text[10:]) / 1000)
    match = CISCO_LIMIT.match(text)
    if match:
        return "Capacités", f"Politique appliquée en {'entrée' if match.group(1).lower() == 'input' else 'sortie'}", place, match.group(2)
    name, state = _toggle(text)
    if name == "negotiation auto":
        return "Liaisons", "Négociation automatique", place, state
    for pattern, label in (
            (r"mtu (\d+)$", "MTU"), (r"(?:speed|duplex) .+$", "Vitesse et duplex"),
            (r"channel-group (.+)$", "Membre d'agrégat"), (r"xconnect (\S+ \d+)", "Circuit L2"),
            (r"ip address (.+)$", "Adresse IP"), (r"isis metric (.+)$", "Métrique IS-IS"),
            (r"ip ospf cost (\d+)$", "Métrique OSPF")):
        match = re.match(pattern, text)
        if match:
            return "Liaisons", label, place, match.group(1) if match.groups() else text
    if (port, unit) not in clients:
        if text.startswith("description "):
            return "Liaisons", "Description", place, text[12:].strip()
        if text == "shutdown":
            return "Liaisons", "État", place, "Désactivé"
    return None


LINE_FACTS = (("login", "Mode de connexion"), ("exec-timeout ", "Délai d'inactivité"),
              ("transport input ", "Protocoles autorisés"), ("access-class ", "ACL d'accès"))


def _cisco_fact(path, clients):
    root, size, text = path[0], len(path), path[-1]
    if INTERFACE.match(root):
        return _cisco_interface(path, clients) if size > 1 else None
    if size == 1:
        if root.startswith("version "):
            return "Système", "Version logicielle", "", root[8:]
        if root.startswith("hostname "):
            return "Système", "Nom d'hôte", "", root[9:]
        match = re.match(r"username (\S+)(?: privilege (\d+))?", root)
        if match:
            # L'empreinte est masquée : son contenu ne peut pas être comparé.
            return "Comptes", "Compte local", match.group(1), f"privilège {match.group(2)}" if match.group(2) else ""
        name, state = _toggle(root)
        if name == "aaa new-model":
            return "Authentification", "Modèle AAA", "", state
        match = re.match(r"aaa (authentication|authorization|accounting) (commands \d+|\S+) (\S+)(?: (.+))?$", root)
        if match:
            kind, what, listed, rest = match.groups()
            target = f"{kind} {what}" + (f" {listed}" if rest else "")
            return "Authentification", "Règle AAA", target, rest or listed
        match = re.match(r"(tacacs|radius)-server (host \S+|key)", root)
        if match:
            return "Authentification", f"Serveur {match.group(1).upper()}", match.group(2), ""
        match = re.match(r"ip (tacacs|radius) source-interface (.+)$", root)
        if match:
            return "Authentification", f"Interface source {match.group(1).upper()}", "", match.group(2)
        match = re.match(r"access-list (\S+) (.+)$", root)
        if match:
            return "Filtrage", "Entrée d'ACL", f"{match.group(1)} · {match.group(2)}", ""
    match = re.match(r"aaa group server \S+ (\S+)", root)
    if match:
        return "Authentification", "Groupe AAA", match.group(1), text if size == 2 else ""
    match = re.match(r"(tacacs|radius) server (\S+)", root)
    if match:
        return ("Authentification", f"Serveur {match.group(1).upper()}", match.group(2),
                text if size == 2 and text.startswith(("address ", "port ", "timeout ")) else "")
    if size == 2 and root.startswith("line "):
        for prefix, label in LINE_FACTS:
            if text.startswith(prefix):
                return "Authentification", label, root, text if prefix == "login" else text[len(prefix):]
    match = POLICY_MAP.match(root)
    if match and size > 1:
        rate = POLICE.search(text)
        if rate:
            return "Capacités", "Débit de la politique", match.group(1), _rate(rate.group(1) + (rate.group(2) or "").lower())
    match = re.match(r"ip access-list \S+ (\S+)", root)
    if match and size == 2:
        return "Filtrage", "Entrée d'ACL", f"{match.group(1)} · {text}", ""
    if root.startswith("router bgp ") and size > 1:
        match = re.match(r"neighbor (\S+) (remote-as .+|description .+|shutdown)$", text)
        if match:
            return "Liaisons", "Voisin BGP", match.group(1), match.group(2)
    return None


def _is_cisco(lines):
    return "!" in lines and any(line.startswith(("hostname ", "interface ", CISCO_PREFIX)) for line in lines)


def _read(lines):
    facts, others = {}, Counter()
    cisco = _is_cisco(lines)
    interpret = _cisco_fact if cisco else _fact
    if cisco:
        _cisco_header(lines, facts)
    # Commentaires ajoutés par Oxidized et non interprétés (image, licences, matériel).
    for _index, line in _preamble(lines):
        body = line[1:].strip()
        known = CISCO_HEADER.match(line) or line.startswith(HEADER_PREFIX)
        if body and not known and (cisco or not HARDWARE.match(re.split(r"\s{2,}", body)[0])):
            others[("Commentaires Oxidized", body), False] += 1
    index = header_index(lines)
    match = HEADER.match(lines[index]) if index is not None else None
    if match:
        day, hour, zone, account = match.groups()
        facts["Agents", "Dernier commit de l'équipement", ""] = [f"{account}, {'/'.join(reversed(day.split('-')))} {hour} {zone}"]
    _hardware(lines, facts)
    clients = {(s.port, s.unit) for s in read_services(lines)}
    previous = None
    for _number, parents, text, inactive in _statements(lines):
        path = [*parents, text]
        fact = interpret(path, clients)
        if fact:
            domain, label, target, value = fact
            values = facts.setdefault((domain, label, target), [])
            if value:
                values.append(value + (" (inactif)" if inactive else ""))
        # Un bloc parent n'est pas une modification en soi : seules les
        # directives sans enfant comptent dans « Autres ».
        if previous and parents[:len(previous[0])] != previous[0]:
            others[tuple(previous[0]), previous[1]] += 1
        previous = None if fact else (path, inactive)
    if previous:
        others[tuple(previous[0]), previous[1]] += 1
    return facts, others


def _value(facts, key):
    """Valeur affichée ; « Présent » si l'élément existe sans détail lisible."""
    return (", ".join(facts[key]) or "Présent") if key in facts else ""


def compare_configurations(old_lines, new_lines):
    """Changements interprétés ; vide si le format n'est ni Junos hiérarchique ni Cisco IOS."""
    if not (_is_cisco(old_lines) or _is_cisco(new_lines)) and not any(line in ("system {", "interfaces {") for lines in (old_lines, new_lines) for line in lines):
        return []
    (old, old_others), (new, new_others) = _read(old_lines), _read(new_lines)
    rows = []
    for key in dict.fromkeys([*old, *new]):
        before, after = _value(old, key), _value(new, key)
        if before != after:
            rows.append(Insight(*key, before, after))
    sections = {}
    for side, difference in ((0, old_others - new_others), (1, new_others - old_others)):
        for (path, _inactive), count in difference.items():
            sections.setdefault(" › ".join(path[:2] if len(path) > 2 else path[:1]), [0, 0])[side] += count
    for section, (removed, added) in sections.items():
        rows.append(Insight("Autres", "Directives non interprétées", section,
                            f"{removed} retirée{'s' if removed > 1 else ''}" if removed else "",
                            f"{added} ajoutée{'s' if added > 1 else ''}" if added else ""))
    return sorted(rows, key=lambda r: DOMAINS.index(r.domain))
