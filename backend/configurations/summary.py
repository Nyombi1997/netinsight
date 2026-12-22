"""Classement prudent, sur les seules lignes déjà masquées."""
import re
from collections import Counter

UNKNOWN = "Modification de configuration non classifiée"


def classify(line):
    text = line.strip()
    if re.match(r"(?i)^(?:aaa authentication|authentication|username|enable secret|password|secret|login authentication)\b", text):
        return "Authentification", "Paramètre masqué"
    if re.fullmatch(r"interface [\w./:-]+", text):
        return "Interface", text
    if re.fullmatch(r"(?:vlan|switchport access vlan|encapsulation dot1Q) [1-9]\d{0,3}", text):
        return "VLAN", text.split()[-1]
    if re.fullmatch(r"switchport trunk allowed vlan [0-9,-]+", text):
        return "VLAN", text.split()[-1]
    if re.fullmatch(r"(?:speed|bandwidth) [1-9]\d*", text):
        key, value = text.split()
        return "Débit", value + (" Mbps" if key == "speed" else " kbit/s")
    if text in ("shutdown", "no shutdown"):
        return "État administratif", "Désactivé" if text == "shutdown" else "Activé"
    for pattern, label in ((r"description .+", "Description"), (r"ip route .+", "Route"),
                           (r"(?:ip )?access-list .+", "ACL")):
        if re.fullmatch(pattern, text):
            return label, "Directive"
    return UNKNOWN, "Ligne"


def _contexts(lines):
    """Limiter les rapprochements aux blocs IOS uniques et indentés."""
    names = Counter(line for line in lines if line.startswith("interface "))
    context = None
    keys = {}
    for index, line in enumerate(lines):
        if not line.startswith((" ", "\t")):
            context = line if names[line] == 1 and classify(line)[0] == "Interface" else None
        elif context:
            label, _ = classify(line)
            if label in ("Débit", "État administratif", "Description", "VLAN"):
                family = "shutdown" if label == "État administratif" else line.strip().rsplit(" ", 1)[0]
                if label == "Description":
                    family = "description"
                keys[index] = (context, family)
    occurrences = Counter(keys.values())
    return {i: key for i, key in keys.items() if occurrences[key] == 1}


def _acl_entries(lines):
    entries = set()
    in_acl = False
    for index, line in enumerate(lines):
        if not line.startswith((" ", "\t")):
            in_acl = bool(re.fullmatch(r"ip access-list (?:standard|extended) [\w.-]+", line))
        elif in_acl and re.fullmatch(r"(?:\d+ )?(?:permit|deny) .+", line.strip()):
            entries.add(index)
    return entries


def summarize(old, new, operations):
    before, after = _contexts(old), _contexts(new)
    old_acl, new_acl = _acl_entries(old), _acl_entries(new)
    rows = Counter()
    removed, added = {}, {}
    for tag, i, j, k, l in operations:
        if tag == "equal":
            continue
        for index in range(i, j):
            label, value = ("ACL", "Règle") if index in old_acl else classify(old[index])
            if index in before:
                removed[before[index]] = (label, value)
            else:
                rows[label, value, "—"] += 1
        for index in range(k, l):
            label, value = ("ACL", "Règle") if index in new_acl else classify(new[index])
            if index in after:
                added[after[index]] = (label, value)
            else:
                rows[label, "—", value] += 1
    for key in dict.fromkeys([*removed, *added]):
        label = (removed.get(key) or added[key])[0]
        left = removed[key][1] if key in removed else "—"
        right = added[key][1] if key in added else "—"
        rows[f"{label} · {key[0]}", left, right] += 1
    return [(*key, n) for key, n in rows.items()]
