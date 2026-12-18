"""Rapprochement des sources : NetBox <-> Oxidized <-> Git.

Ce service ne contacte aucune source : il travaille uniquement sur les
données déjà importées (les dernières données valides de chaque source).

Règles NetBox <-> Oxidized (voir docs/synchronisation.md) :
1. Nom exact unique sans conflit d'IP          -> association automatique.
2. Nom normalisé unique sans conflit d'IP      -> association contrôlée.
3. Nom en doublon, une seule IP concordante    -> association par nom et IP,
                                                  anomalie signalée.
4. IP identique mais nom différent             -> validation manuelle.
5. Nom d'un équipement, IP d'un autre          -> conflit, aucune fusion.
6. Plusieurs candidats sans départage          -> ambigu, données séparées.
7. Aucun candidat                              -> équipement « non référencé ».
Une association existante est conservée lors d'un renommage NetBox
(identifiant NetBox stable), avec une anomalie à vérifier.
Un équipement ne peut être associé qu'à une seule source active.
Une décision manuelle n'est jamais modifiée.

Règles Oxidized <-> Git : un fichier correspond au nœud dont le nom
complet (ou le nom, pour un fichier à la racine) est égal à son chemin ;
plusieurs candidats -> aucun rattachement.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from configurations.models import ConfigFile
from devices.models import Device
from integrations.models import OxidizedNode, Source, SourceMatch, SourceState, SyncAnomaly


STAGE = Source.MATCHING

M = SourceMatch.Method
S = SourceMatch.Status
K = SyncAnomaly.Kind
SEV = SyncAnomaly.Severity


@dataclass
class Decision:
    device: object = None
    method: str = M.NONE
    status: str = S.UNREFERENCED
    candidates: list = field(default_factory=list)
    detail: str = ""
    anomaly: tuple = None  # (kind, severity, message)

    @property
    def linked(self):
        return self.device is not None


def _names(devices):
    return ", ".join(sorted(f"#{d.netbox_id}" for d in devices))


class DeviceIndex:
    def __init__(self, devices):
        self.by_name = defaultdict(list)
        self.by_norm = defaultdict(list)
        self.by_ip = defaultdict(list)
        for device in devices:
            if device.name:
                self.by_name[device.name].append(device)
            if device.normalized_name:
                self.by_norm[device.normalized_name].append(device)
            if device.primary_ip:
                self.by_ip[device.primary_ip].append(device)


def _by_name(node, devices, method, linked_status, index):
    """Décision lorsque des équipements portent le nom du nœud."""
    ip_devices = index.by_ip.get(node.ip, []) if node.ip else []
    if len(devices) == 1:
        device = devices[0]
        others = [d for d in ip_devices if d.pk != device.pk]
        if others:
            return Decision(
                None, method, S.CONFLICT, [device, *others],
                "Le nom désigne un équipement et l'IP un autre.",
                (K.NAME_IP_CONFLICT, SEV.ERROR,
                 f"Source « {node.full_name} » : le nom correspond à {_names([device])} "
                 f"mais l'IP {node.ip} appartient à {_names(others)}. Aucune fusion automatique."),
            )
        if method == M.EXACT_NAME:
            return Decision(device, method, linked_status, [], "Nom exact unique.")
        return Decision(
            device, method, linked_status, [], "Nom normalisé unique.",
            (K.NORMALIZED_MATCH, SEV.INFO,
             f"Source « {node.full_name} » associée à « {device.name} » ({_names([device])}) "
             "par nom normalisé (casse ou séparateurs différents)."),
        )

    concordant = [d for d in devices if node.ip and d.primary_ip == node.ip]
    if len(concordant) == 1:
        device = concordant[0]
        return Decision(
            device, M.NAME_IP, S.WARNING, list(devices),
            "Nom en doublon, départagé par l'IP.",
            (K.NAME_IP_MATCH, SEV.WARNING,
             f"Source « {node.full_name} » : nom porté par {len(devices)} équipements "
             f"({_names(devices)}), associée à {_names([device])} par l'IP {node.ip}."),
        )
    return Decision(
        None, method, S.AMBIGUOUS, list(devices),
        "Plusieurs équipements portent ce nom.",
        (K.AMBIGUOUS_MATCH, SEV.WARNING,
         f"Source « {node.full_name} » : {len(devices)} équipements candidats "
         f"({_names(devices)}) sans départage possible. Données conservées séparément."),
    )


def decide(node, index):
    """Décision de rapprochement d'un nœud Oxidized (sans écriture)."""
    exact = index.by_name.get(node.name, [])
    if exact:
        return _by_name(node, exact, M.EXACT_NAME, S.AUTO, index)
    normalized = index.by_norm.get(node.normalized_name, []) if node.normalized_name else []
    if normalized:
        return _by_name(node, normalized, M.NORMALIZED_NAME, S.CONTROLLED, index)
    ip_devices = index.by_ip.get(node.ip, []) if node.ip else []
    if ip_devices:
        return Decision(
            None, M.IP_ONLY, S.TO_VERIFY, list(ip_devices),
            "IP identique, nom différent.",
            (K.IP_ONLY_MATCH, SEV.WARNING,
             f"Source « {node.full_name} » : l'IP {node.ip} correspond à "
             f"« {ip_devices[0].name} » ({_names(ip_devices)}) mais le nom diffère. "
             "Validation manuelle nécessaire."),
        )
    return Decision(
        None, M.NONE, S.UNREFERENCED, [], "Aucun équipement NetBox correspondant.",
        (K.UNREFERENCED, SEV.INFO,
         f"Source « {node.full_name} » absente de NetBox : équipement non référencé."),
    )


def _existing_match(node):
    try:
        return node.match
    except SourceMatch.DoesNotExist:
        return None


def _synthetic_device(node, now):
    key = f"oxidized:{node.full_name}"[:300]
    device = Device.objects.filter(source_key=key).first()
    if device is None:
        device = Device.objects.create(
            source_key=key, name=node.name, normalized_name=node.normalized_name,
            first_seen_at=now, last_seen_at=now,
            status=Device.Status.UNREFERENCED,
            identification_status=Device.Identification.UNREFERENCED,
        )
        return device, True
    return device, False


def reconcile_devices(anomalies, now, stats):
    netbox_devices = list(Device.objects.filter(netbox_id__isnull=False, in_netbox=True))
    index = DeviceIndex(netbox_devices)
    nodes = list(OxidizedNode.objects.select_related("match", "match__device").order_by("full_name"))
    present = [n for n in nodes if n.is_present]

    decisions = {}
    for node in present:
        stats.analysed += 1
        existing = _existing_match(node)
        if existing and existing.is_manual:
            decisions[node.pk] = Decision(
                existing.device, existing.method, existing.status,
                list(existing.candidates.all()), existing.detail,
            )
            continue
        decision = decide(node, index)
        previous = existing.device if existing and existing.status in SourceMatch.LINKED_STATUSES else None
        if (
            not decision.linked
            and decision.status in (S.UNREFERENCED, S.TO_VERIFY)
            and previous is not None
            and previous.netbox_id is not None
            and previous.in_netbox
            and (decision.status == S.UNREFERENCED
                 or [d.pk for d in decision.candidates] == [previous.pk])
        ):
            decision = Decision(
                previous, M.PREVIOUS, S.WARNING, [],
                "Association conservée malgré un nom différent (renommage).",
                (K.RENAMED_DEVICE, SEV.WARNING,
                 f"Source « {node.full_name} » toujours associée à #{previous.netbox_id} "
                 f"renommé « {previous.name} » dans NetBox : renommage à confirmer dans Oxidized."),
            )
        decisions[node.pk] = decision

    # Un équipement ne peut être revendiqué que par une seule source.
    claims = defaultdict(list)
    for node in present:
        decision = decisions[node.pk]
        if decision.linked and decision.device.netbox_id is not None:
            claims[decision.device.pk].append(node)
    for claimers in claims.values():
        if len(claimers) < 2:
            continue
        device = decisions[claimers[0].pk].device
        keepers = [
            n for n in claimers
            if (m := _existing_match(n)) and m.is_active and m.device_id == device.pk
        ]
        keep = keepers[0] if len(keepers) == 1 else None
        for node in claimers:
            if node is keep:
                continue
            decisions[node.pk] = Decision(
                None, decisions[node.pk].method, S.CONFLICT, [device],
                "Équipement déjà revendiqué par une autre source.",
                (K.NAME_IP_CONFLICT, SEV.ERROR,
                 f"Source « {node.full_name} » : {_names([device])} est revendiqué par "
                 f"{len(claimers)} sources Oxidized. Aucune association automatique."),
            )

    synthetic_created = 0
    for node in present:
        decision = decisions[node.pk]
        if decision.status == S.UNREFERENCED and not decision.linked:
            decision.device, created = _synthetic_device(node, now)
            synthetic_created += int(created)
        if decision.anomaly:
            kind, severity, message = decision.anomaly
            target = decision.device if decision.device and decision.device.netbox_id else None
            anomalies.add(kind, node.full_name, message, severity=severity, device=target, node=node)

    # Application en deux temps pour respecter l'unicité « une source
    # active par équipement » : libération puis attribution.
    results = {"created": 0, "updated": 0, "unchanged": 0}
    targets = {}
    for node in nodes:
        existing = _existing_match(node)
        if node.is_present:
            d = decisions[node.pk]
            targets[node.pk] = (existing, {
                "device": d.device, "method": d.method, "status": d.status,
                "is_active": True, "detail": d.detail[:500],
            }, sorted(c.pk for c in d.candidates))
        elif existing is not None:
            targets[node.pk] = (existing, {
                "device": existing.device, "method": existing.method,
                "status": existing.status, "is_active": False, "detail": existing.detail,
            }, None)

    snapshots = {
        node_pk: (e.device_id, e.method, e.status, e.is_active, e.detail)
        for node_pk, (e, _, _) in targets.items() if e is not None
    }
    for node_pk, (existing, values, _) in targets.items():
        if existing and existing.device_id and (
            values["device"] is None or existing.device_id != values["device"].pk or not values["is_active"]
        ) and existing.is_active:
            existing.is_active = False
            existing.save(update_fields=["is_active", "updated_at"])

    node_by_pk = {n.pk: n for n in nodes}
    for node_pk, (existing, values, candidates) in targets.items():
        changed = False
        if existing is None:
            match = SourceMatch.objects.create(node=node_by_pk[node_pk], **values)
            results["created"] += 1
        else:
            match = existing
            after_device = values["device"].pk if values["device"] else None
            after = (after_device, values["method"], values["status"],
                     values["is_active"], values["detail"])
            for key, value in values.items():
                setattr(match, key, value)
            if after != (match.device_id, match.method, match.status, match.is_active, match.detail) \
                    or snapshots[node_pk] != after:
                changed = True
                match.save()
        if candidates is not None:
            current = sorted(match.candidates.values_list("pk", flat=True))
            if current != candidates:
                match.candidates.set(candidates)
                changed = True
        if existing is not None:
            results["updated" if changed else "unchanged"] += 1

    stats.details["correspondances"] = results
    stats.details["equipements_non_references_crees"] = synthetic_created
    stats.created += results["created"] + synthetic_created
    stats.updated += results["updated"]
    stats.unchanged += results["unchanged"]


def _file_candidates(path, by_full, by_name):
    if path in by_full:
        return by_full[path]
    if "/" not in path:
        return by_name.get(path, [])
    group, name = path.rsplit("/", 1)
    return [n for n in by_name.get(name, []) if n.group == group]


def reconcile_files(anomalies, stats):
    nodes = list(OxidizedNode.objects.all())
    present_full, present_name = defaultdict(list), defaultdict(list)
    absent_full, absent_name = defaultdict(list), defaultdict(list)
    for node in nodes:
        full, names = (present_full, present_name) if node.is_present else (absent_full, absent_name)
        full[node.full_name].append(node)
        names[node.name].append(node)

    files = list(ConfigFile.objects.filter(is_present=True).select_related("node"))
    assignment = {}
    for cf in files:
        candidates = _file_candidates(cf.path, present_full, present_name)
        if len(candidates) == 1:
            assignment[cf.pk] = candidates[0]
            continue
        if len(candidates) > 1:
            assignment[cf.pk] = None
            anomalies.add(
                K.AMBIGUOUS_FILE, cf.path,
                f"Fichier Git « {cf.path} » : {len(candidates)} sources Oxidized possibles, aucun rattachement.",
                config_path=cf.path,
            )
            continue
        historical = _file_candidates(cf.path, absent_full, absent_name)
        assignment[cf.pk] = historical[0] if len(historical) == 1 else (
            cf.node if cf.node and not cf.node.is_present else None
        )
        anomalies.add(
            K.ORPHAN_HISTORY, cf.path,
            f"Fichier Git « {cf.path} » sans source Oxidized active : historique orphelin conservé.",
            node=assignment[cf.pk], config_path=cf.path,
        )

    per_node = defaultdict(list)
    for cf in files:
        node = assignment.get(cf.pk)
        if node is not None and node.is_present:
            per_node[node.pk].append(cf)
    for node_pk, node_files in per_node.items():
        if len(node_files) > 1:
            for cf in node_files:
                assignment[cf.pk] = None
                anomalies.add(
                    K.AMBIGUOUS_FILE, cf.path,
                    f"Fichier Git « {cf.path} » : plusieurs fichiers pour la même source, aucun rattachement.",
                    config_path=cf.path,
                )

    changed = 0
    for cf in files:
        target = assignment.get(cf.pk)
        if cf.node_id != (target.pk if target else None):
            cf.node = target
            cf.save(update_fields=["node"])
            changed += 1
    stats.details["fichiers_rattaches_modifies"] = changed

    git_state = SourceState.objects.filter(source=Source.GIT).first()
    if git_state and git_state.last_success_at:
        linked = {cf.node_id for cf in files if cf.node_id and assignment.get(cf.pk)}
        for node in nodes:
            if node.is_present and node.pk not in linked:
                anomalies.add(
                    K.MISSING_CONFIG, node.full_name,
                    f"Source « {node.full_name} » sans fichier de configuration dans Git.",
                    node=node,
                )
