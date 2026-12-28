"""Extraction structurée sur les seules lignes déjà masquées du lecteur."""
import re
from collections import defaultdict
from configurations.masking import EXTRA
from configurations.services import _statements
from .units import bps

TOKEN = r"[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,79}"
DIR = {"input": "rx", "output": "tx", "inbound": "rx", "outbound": "tx"}


def limit(text, scale):
    match = re.fullmatch(r"(shape average|police(?: cir)?|car cir|bandwidth-limit|shaping-rate) "
                         r"(\d+[kmgt]?)(?: pir (\d+))?", text, re.I)
    if not match:
        return {}
    kind, rate, peak = match.groups()
    base = bps(rate, scale)
    maximum = bps(peak, scale) if peak else base
    if not base or not maximum or maximum < base:
        return {}
    result = {"method": kind, "maximum": maximum}
    if "police" in kind or "car" in kind:
        result.update(cir=base, pir=maximum if peak else None)
    return result


def junos(lines):
    for _, parents, text, inactive in _statements(lines):
        if not inactive:
            yield text[4:] if text.startswith("set ") else " ".join([*parents, text])


def parse(lines, rules=()):
    policies = defaultdict(list)
    ports = defaultdict(dict)
    links = defaultdict(list)
    filters = defaultdict(list)
    classes = defaultdict(set)
    used = set()
    warnings = set()
    for _, parents, text, inactive in _statements(lines):
        if inactive:
            continue
        root = parents[0] if parents else text
        policy = re.fullmatch(f"(policy-map|traffic behavior|traffic policy) ({TOKEN})", root)
        if policy:
            kind, name = policy.groups()
            policies[name]
            if text.startswith("class "):
                classes[name].add(text)
            if text.startswith(("shape ", "police ", "car ", "service-policy ")):
                policies[name].append(limit(text, 1000 if kind == "traffic behavior" else 1))
            if m := re.fullmatch(f"classifier {TOKEN} behavior ({TOKEN})(?: precedence [0-9]+)?", text):
                filters[name].append(m[1])
            continue
        if not (m := re.fullmatch(f"interface ({TOKEN})", root)):
            continue
        port = m[1]
        for part in [*parents, text]:
            if instance := re.fullmatch(r"service instance (\d+) ethernet", part):
                port += ":" + instance[1]
        facts = ports[port]
        if m := re.fullmatch(f"service-policy (input|output) ({TOKEN})", text):
            links[port].append((DIR[m[1]], m[2]))
        elif m := re.fullmatch(f"traffic-policy ({TOKEN}) (inbound|outbound)", text):
            links[port].append((DIR[m[2]], m[1]))
        elif m := re.fullmatch("qos car (inbound|outbound) (.+)", text):
            links[port].append((DIR[m[1]], limit("car " + m[2], 1000)))
        elif text.startswith("description "):
            facts["description"] = text[12:]
        elif text == "shutdown":
            facts["down"] = True
        elif text.startswith(("channel-group ", "eth-trunk ")):
            facts["member"] = True
        elif m := re.fullmatch(r"bandwidth (\d+)", text):
            facts["administrative"] = bps(m[1], 1000)
        elif m := re.fullmatch(r"(?:encapsulation dot1[qQ]|vlan-type dot1q) (\d+)", text):
            facts["vlan"] = m[1]

    for text in junos(lines):
        if m := re.fullmatch(f"firewall policer ({TOKEN}) if-exceeding (bandwidth-limit .+)", text):
            policies[m[1]].append(limit(m[2], 1))
        elif m := re.fullmatch(f"firewall (?:family inet )?filter ({TOKEN}) term {TOKEN} then policer ({TOKEN})", text):
            filters[m[1]].append(m[2])
        elif m := re.fullmatch(f"(class-of-service )?interfaces ({TOKEN}) unit (\\d+) (.+)", text):
            port = m[2] + "." + m[3]
            facts = ports[port]
            cmd = m[4]
            if p := re.fullmatch(f"(?:family inet )?(?:policer |filter )?(input|output)(?:-policer)? ({TOKEN})", cmd):
                links[port].append((DIR[p[1]], p[2]))
            elif cmd.startswith("shaping-rate "):
                links[port].append(("tx", limit(cmd, 1)))
            elif cmd.startswith("description "):
                facts["description"] = cmd[12:].strip('";')
            elif cmd == "disable":
                facts["down"] = True
            elif cmd.startswith("vlan-id ") and cmd[8:].isdigit():
                facts["vlan"] = cmd[8:14]
        elif m := re.fullmatch(f"interfaces ({TOKEN}) ether-options 802.3ad {TOKEN}", text):
            ports[m[1]]["member"] = True
        elif m := re.fullmatch(f"interfaces ({TOKEN}) disable", text):
            ports[m[1]]["down"] = True

    for port, facts in ports.items():
        desc = facts.pop("description", "")
        matches = [r for r in rules if desc.startswith(r.prefix)]
        if len(matches) == 1:
            rule = matches[0]
            if re.fullmatch(TOKEN, desc[len(rule.prefix):]) and not EXTRA.search(desc):
                facts.update(candidate=desc[len(rule.prefix):], rule=rule.pk, category=rule.category)
        elif matches:
            facts["issue"] = "Identification ambiguë"
        parent = ports.get(port.split(".")[0].split(":")[0], {})
        if parent.get("member"):
            facts["member"] = True
        if parent.get("down"):
            facts["down"] = True
        names = []
        for direction, target in links[port]:
            if isinstance(target, str):
                names.append(target if not EXTRA.search(target) else "Masquée")
                used.add(target)
                refs = filters.get(target, [target])
                used.update(refs)
                options = policies.get(refs[0], []) if len(refs) == 1 else []
                data = options[0] if len(options) == 1 and (not classes[target] or classes[target] == {"class class-default"}) else {}
                if hint := re.search(r"(\d+[KMGT])$", target, re.I):
                    if data and bps(hint[1]) != data["maximum"]:
                        facts["issue"] = "Nom de politique incohérent"
            else:
                data = target
            if direction in facts or not data:
                facts.pop(direction + "_qos", None)
                facts["issue"] = "Limitation non résolue ou partagée"
                facts[direction] = None
            else:
                facts[direction] = data["maximum"]
                facts[direction + "_qos"] = data
        facts["policy"] = " / ".join(names)[:200]
    if policies.keys() - used:
        warnings.add("Politique inutilisée")
    if not ports:
        warnings.add("Configuration non interprétée")
    return ports, ", ".join(sorted(warnings))
