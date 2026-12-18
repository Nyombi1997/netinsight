"""Indicateurs de synthèse calculés à partir de la base (rapports, tests)."""

from django.db.models import Count, Q

from configurations.models import ConfigFile, ConfigVersion, GitCommit
from devices.models import Device, DeviceType, Manufacturer, Region, Site
from integrations.models import OxidizedNode, SourceMatch, SyncAnomaly


def database_summary():
    netbox = Device.objects.filter(netbox_id__isnull=False, in_netbox=True)
    duplicate_names = (netbox.exclude(normalized_name="").values("normalized_name")
                       .annotate(n=Count("id")).filter(n__gt=1).count())
    nodes = OxidizedNode.objects.filter(is_present=True)
    present_files = ConfigFile.objects.filter(is_present=True)
    return {
        "equipements_netbox": netbox.count(),
        "equipements_avec_ip_principale": netbox.filter(primary_ip__isnull=False).count(),
        "equipements_sans_ip_principale": netbox.filter(primary_ip__isnull=True).count(),
        "noms_en_doublon": duplicate_names,
        "sites": Site.objects.count(),
        "regions": Region.objects.count(),
        "constructeurs": Manufacturer.objects.count(),
        "modeles": DeviceType.objects.count(),
        "noeuds_oxidized": nodes.count(),
        "collectes_succes": nodes.filter(collection_status="success").count(),
        "collectes_echec": nodes.filter(collection_status="failure").count(),
        "fichiers_git_presents": present_files.count(),
        "fichiers_rattaches": present_files.filter(node__is_present=True).count(),
        "historiques_orphelins": present_files.filter(
            Q(node__isnull=True) | Q(node__is_present=False)).count(),
        "noeuds_sans_fichier": nodes.exclude(config_files__is_present=True).count(),
        "commits": GitCommit.objects.filter(is_reachable=True).count(),
        "versions": ConfigVersion.objects.count(),
        "correspondances": dict(
            SourceMatch.objects.filter(is_active=True).values_list("status")
            .annotate(n=Count("id")).order_by("status")
        ),
        "statuts_equipements": dict(
            Device.objects.values_list("status").annotate(n=Count("id")).order_by("status")
        ),
        "anomalies_ouvertes": dict(
            SyncAnomaly.objects.filter(is_open=True).values_list("kind")
            .annotate(n=Count("id")).order_by("kind")
        ),
    }
