"""Consolidation : agrégats Git, présence, statut de collecte et statut métier.

Trois dimensions sont distinguées sur chaque équipement :
- présence dans les sources (in_netbox, in_oxidized, in_git) ;
- statut de collecte (copié de la source Oxidized active) ;
- statut de rapprochement (identification_status).
Le statut métier (status) en fait la synthèse pour l'affichage.
Un équipement absent d'Oxidized est « non supervisé », jamais en échec.
"""

from collections import defaultdict
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, Max, Min, Sum
from django.db.models.functions import TruncDate

from configurations.models import ChangeStatistic, ConfigFile, ConfigVersion
from devices.models import Device
from integrations.models import OxidizedNode, SourceMatch

from .common import save_if_changed

S = SourceMatch.Status
UNRESOLVED = (S.TO_VERIFY, S.AMBIGUOUS, S.CONFLICT)
# Associations actives : NetBox (liées) ou équipement non référencé.
ACTIVE_STATUSES = (*SourceMatch.LINKED_STATUSES, S.UNREFERENCED)

IDENTIFICATION_BY_METHOD = {
    SourceMatch.Method.EXACT_NAME: Device.Identification.MATCHED,
    SourceMatch.Method.NORMALIZED_NAME: Device.Identification.NORMALIZED,
    SourceMatch.Method.NAME_IP: Device.Identification.NAME_IP,
    SourceMatch.Method.PREVIOUS: Device.Identification.RENAMED,
    SourceMatch.Method.MANUAL: Device.Identification.MANUAL,
}

COLLECTION_TO_STATUS = {
    OxidizedNode.CollectionStatus.SUCCESS: Device.Status.SUCCESS,
    OxidizedNode.CollectionStatus.FAILURE: Device.Status.FAILURE,
    OxidizedNode.CollectionStatus.PENDING: Device.Status.PENDING,
    OxidizedNode.CollectionStatus.UNKNOWN: Device.Status.PENDING,
}


def refresh_file_aggregates():
    """Recalcule les totaux des fichiers à partir des versions accessibles."""
    totals = {
        row["config_file"]: row
        for row in (ConfigVersion.objects.filter(commit__is_reachable=True)
                    .values("config_file")
                    .annotate(n=Count("id"), added=Sum("lines_added"), removed=Sum("lines_removed"),
                              first=Min("committed_at"), last=Max("committed_at")))
    }
    updated = 0
    for cf in ConfigFile.objects.all():
        row = totals.get(cf.pk, {})
        values = {
            "version_count": row.get("n", 0),
            "lines_added_total": row.get("added") or 0,
            "lines_removed_total": row.get("removed") or 0,
            "first_commit_at": row.get("first", cf.first_commit_at),
            "last_commit_at": row.get("last"),
        }
        if save_if_changed(cf, values) == "updated":
            updated += 1
    return updated


def rebuild_change_statistics():
    """Statistiques quotidiennes (jour du fuseau du portail), idempotentes."""
    tz = ZoneInfo(settings.TIME_ZONE)
    rows = (ConfigVersion.objects.filter(commit__is_reachable=True)
            .annotate(day=TruncDate("committed_at", tzinfo=tz))
            .values("config_file", "day")
            .annotate(n=Count("id"), added=Sum("lines_added"), removed=Sum("lines_removed")))
    wanted = {(r["config_file"], r["day"]): r for r in rows}
    existing = {(s.config_file_id, s.day): s for s in ChangeStatistic.objects.all()}

    created = updated = 0
    to_create = []
    for key, row in wanted.items():
        values = {"versions": row["n"], "lines_added": row["added"] or 0,
                  "lines_removed": row["removed"] or 0}
        stat = existing.get(key)
        if stat is None:
            to_create.append(ChangeStatistic(config_file_id=key[0], day=key[1], **values))
            created += 1
        elif save_if_changed(stat, values) == "updated":
            updated += 1
    ChangeStatistic.objects.bulk_create(to_create, batch_size=500)
    # Statistiques dérivées devenues sans objet (historique réécrit).
    stale = [s.pk for key, s in existing.items() if key not in wanted]
    removed = ChangeStatistic.objects.filter(pk__in=stale).delete()[0] if stale else 0
    return {"creees": created, "modifiees": updated, "retirees": removed}


def _history_files(nodes, files_by_node):
    files = {}
    for node in nodes:
        for cf in files_by_node.get(node.pk, []):
            for item in cf.lineage():
                files[item.pk] = item
    return list(files.values())


def consolidate_devices(now):
    matches = list(SourceMatch.objects.select_related("node").prefetch_related("candidates"))
    nodes_by_device = defaultdict(list)
    active_by_device = {}
    to_verify = set()
    for match in matches:
        if match.device_id:
            nodes_by_device[match.device_id].append(match.node)
            if match.is_active and match.node.is_present and match.status in ACTIVE_STATUSES:
                active_by_device[match.device_id] = match
        if match.is_active and match.node.is_present and match.status in UNRESOLVED:
            to_verify.update(c.pk for c in match.candidates.all())

    all_files = {cf.pk: cf for cf in ConfigFile.objects.all()}
    files_by_node = defaultdict(list)
    for cf in all_files.values():
        cf.renamed_from = all_files.get(cf.renamed_from_id)
        if cf.node_id:
            files_by_node[cf.node_id].append(cf)

    counts = {"created": 0, "updated": 0, "unchanged": 0}
    for device in Device.objects.all():
        match = active_by_device.get(device.pk)
        node = match.node if match else None
        history_nodes = nodes_by_device.get(device.pk, [])
        files = _history_files(history_nodes, files_by_node)
        reachable_files = [f for f in files if f.version_count or f.last_commit_at]
        latest_node = max(
            history_nodes, key=lambda n: n.last_attempt_at or n.first_seen_at, default=None
        )

        values = {
            "in_oxidized": node is not None,
            "in_git": bool(node and any(cf.is_present for cf in files_by_node.get(node.pk, []))),
            "collection_ip": node.ip if node else None,
            "oxidized_model": node.model if node else (latest_node.model if latest_node else ""),
            "collection_status": node.collection_status if node else Device.CollectionStatus.NONE,
            "last_attempt_at": (node or latest_node).last_attempt_at if (node or latest_node) else None,
            "last_attempt_status": (node or latest_node).last_attempt_status if (node or latest_node) else "",
            "last_success_at": max(
                (n.last_success_at for n in history_nodes if n.last_success_at), default=device.last_success_at
            ),
            "last_collection_duration": node.last_duration if node else None,
            "version_count": sum(f.version_count for f in reachable_files),
            "lines_added_total": sum(f.lines_added_total for f in reachable_files),
            "lines_removed_total": sum(f.lines_removed_total for f in reachable_files),
            "last_change_at": max((f.last_commit_at for f in reachable_files if f.last_commit_at), default=None),
        }

        observed = {}
        if device.netbox_id is None:
            # Équipement connu uniquement d'Oxidized.
            values["name"] = node.name if node else device.name
            values["normalized_name"] = node.normalized_name if node else device.normalized_name
            if node:
                values["archived_at"] = None
                observed["last_seen_at"] = node.last_seen_at
            else:
                values["archived_at"] = device.archived_at or now

        values["identification_status"] = _identification(device, match, to_verify)
        values["status"] = _business_status(device, values, match, to_verify)
        counts[save_if_changed(device, values, always=observed)] += 1
    return counts


def assign_versions_to_devices():
    """Rattache chaque version de configuration à son équipement.

    Même règle que les agrégats : fichiers des sources associées à
    l'équipement et leurs prédécesseurs (renommages). Les versions d'un
    historique orphelin restent sans équipement. Idempotent.
    """
    all_files = {cf.pk: cf for cf in ConfigFile.objects.all()}
    files_by_node = defaultdict(list)
    for cf in all_files.values():
        cf.renamed_from = all_files.get(cf.renamed_from_id)
        if cf.node_id:
            files_by_node[cf.node_id].append(cf)

    file_device = {}
    matches = (SourceMatch.objects.filter(device__isnull=False)
               .order_by("-is_active", "id").values_list("device_id", "node_id"))
    for device_id, node_id in matches:
        for cf in files_by_node.get(node_id, []):
            for item in cf.lineage():
                file_device.setdefault(item.pk, device_id)

    by_device = defaultdict(list)
    for file_id, device_id in file_device.items():
        by_device[device_id].append(file_id)
    updated = 0
    for device_id, file_ids in by_device.items():
        updated += (ConfigVersion.objects.filter(config_file_id__in=file_ids)
                    .exclude(device_id=device_id).update(device_id=device_id))
    updated += (ConfigVersion.objects.exclude(config_file_id__in=list(file_device))
                .filter(device__isnull=False).update(device=None))
    return updated


def _identification(device, match, to_verify):
    if match is not None:
        if device.netbox_id is None:
            return Device.Identification.UNREFERENCED
        return IDENTIFICATION_BY_METHOD.get(match.method, Device.Identification.MATCHED)
    if device.pk in to_verify:
        return Device.Identification.TO_VERIFY
    if device.netbox_id is None:
        return Device.Identification.UNREFERENCED
    return Device.Identification.NONE


def _business_status(device, values, match, to_verify):
    if device.netbox_id is not None and not device.in_netbox:
        return Device.Status.ARCHIVED
    if device.netbox_id is None and match is None:
        return Device.Status.ARCHIVED
    if device.pk in to_verify or (match and match.status == S.WARNING):
        return Device.Status.TO_VERIFY
    if device.netbox_id is None:
        return Device.Status.UNREFERENCED
    if match is None:
        return Device.Status.UNMONITORED
    return COLLECTION_TO_STATUS.get(values["collection_status"], Device.Status.PENDING)
