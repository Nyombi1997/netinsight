"""Référentiel des équipements (métadonnées NetBox consolidées).

Les objets ne sont jamais supprimés par la synchronisation : un
équipement absent de NetBox est archivé (in_netbox = False) et conserve
ses historiques. L'identifiant stable est netbox_id ; le nom n'est
pas unique.
"""

from django.db import models
from django.db.models import Q


class NetBoxObject(models.Model):
    netbox_id = models.PositiveBigIntegerField(
        "identifiant NetBox", null=True, blank=True, unique=True
    )
    first_seen_at = models.DateTimeField("première observation", null=True, blank=True)
    last_seen_at = models.DateTimeField("dernière observation", null=True, blank=True)

    class Meta:
        abstract = True


class Region(NetBoxObject):
    name = models.CharField("nom", max_length=200)
    slug = models.SlugField(max_length=200, blank=True)

    class Meta:
        verbose_name = "région"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Site(NetBoxObject):
    name = models.CharField("nom", max_length=200, db_index=True)
    slug = models.SlugField(max_length=200, blank=True)
    region = models.ForeignKey(
        Region, verbose_name="région", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="sites",
    )

    class Meta:
        verbose_name = "site"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Manufacturer(NetBoxObject):
    name = models.CharField("nom", max_length=200)
    slug = models.SlugField(max_length=200, blank=True)

    class Meta:
        verbose_name = "constructeur"
        ordering = ["name"]

    def __str__(self):
        return self.name


class DeviceType(NetBoxObject):
    manufacturer = models.ForeignKey(
        Manufacturer, verbose_name="constructeur", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="device_types",
    )
    model = models.CharField("modèle", max_length=200)
    slug = models.SlugField(max_length=200, blank=True)

    class Meta:
        verbose_name = "type d'équipement"
        verbose_name_plural = "types d'équipements"
        ordering = ["model"]

    def __str__(self):
        return self.model


class Device(models.Model):
    """Équipement consolidé à partir de NetBox, Oxidized et Git."""

    class Status(models.TextChoices):
        """Statut métier affiché (synthèse des trois dimensions)."""

        SUCCESS = "success", "Succès"
        FAILURE = "failure", "Échec"
        PENDING = "pending", "En attente"
        UNMONITORED = "unmonitored", "Non supervisé"
        ARCHIVED = "archived", "Archivé"
        UNREFERENCED = "unreferenced", "Non référencé"
        TO_VERIFY = "to_verify", "Correspondance à vérifier"

    class CollectionStatus(models.TextChoices):
        SUCCESS = "success", "Succès"
        FAILURE = "failure", "Échec"
        PENDING = "pending", "En attente"
        UNKNOWN = "unknown", "Statut inconnu"
        NONE = "none", "Aucune collecte"

    class Identification(models.TextChoices):
        MATCHED = "matched", "Associé (nom exact)"
        NORMALIZED = "normalized", "Associé (nom normalisé)"
        NAME_IP = "name_ip", "Associé par nom et IP (anomalie)"
        RENAMED = "renamed", "Associé, renommage à vérifier"
        MANUAL = "manual", "Associé manuellement"
        TO_VERIFY = "to_verify", "Correspondance à vérifier"
        NONE = "none", "Aucune source de collecte"
        UNREFERENCED = "unreferenced", "Absent de NetBox"

    # Identité
    netbox_id = models.PositiveBigIntegerField(
        "identifiant NetBox", null=True, blank=True, unique=True
    )
    source_key = models.CharField(
        "clé de source", max_length=300, null=True, blank=True, unique=True,
        help_text="Identifiant des équipements connus uniquement d'Oxidized.",
    )
    name = models.CharField("nom", max_length=255, blank=True, db_index=True)
    normalized_name = models.CharField("nom normalisé", max_length=255, blank=True, db_index=True)

    # Métadonnées NetBox
    primary_ip = models.GenericIPAddressField("IP principale", null=True, blank=True, db_index=True)
    site = models.ForeignKey(
        Site, verbose_name="site", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="devices",
    )
    device_type = models.ForeignKey(
        DeviceType, verbose_name="modèle matériel", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="devices",
    )
    role = models.CharField("rôle", max_length=100, blank=True)
    platform = models.CharField("plateforme", max_length=100, blank=True)
    serial = models.CharField("numéro de série", max_length=100, blank=True, db_index=True)
    netbox_status = models.CharField("statut NetBox", max_length=50, blank=True)
    netbox_status_label = models.CharField("libellé du statut NetBox", max_length=100, blank=True)
    netbox_last_updated = models.DateTimeField("mise à jour NetBox", null=True, blank=True)

    # Collecte (copie de la source Oxidized associée)
    collection_ip = models.GenericIPAddressField("IP de collecte", null=True, blank=True, db_index=True)
    oxidized_model = models.CharField("modèle Oxidized", max_length=100, blank=True)
    collection_status = models.CharField(
        "statut de collecte", max_length=20,
        choices=CollectionStatus.choices, default=CollectionStatus.NONE,
    )
    last_attempt_at = models.DateTimeField("dernière tentative", null=True, blank=True)
    last_attempt_status = models.CharField("résultat de la dernière tentative", max_length=50, blank=True)
    last_success_at = models.DateTimeField("dernière sauvegarde réussie connue", null=True, blank=True)
    last_collection_duration = models.FloatField("durée de collecte (s)", null=True, blank=True)

    # Historique Git (agrégé)
    last_change_at = models.DateTimeField("dernier changement", null=True, blank=True, db_index=True)
    version_count = models.PositiveIntegerField("nombre de versions", default=0)
    lines_added_total = models.PositiveBigIntegerField("lignes ajoutées", default=0)
    lines_removed_total = models.PositiveBigIntegerField("lignes supprimées", default=0)

    # Présence dans les sources
    in_netbox = models.BooleanField("présent dans NetBox", default=False)
    in_oxidized = models.BooleanField("présent dans Oxidized", default=False)
    in_git = models.BooleanField("présent dans Git", default=False)
    first_seen_at = models.DateTimeField("première observation", null=True, blank=True)
    last_seen_at = models.DateTimeField("dernière observation", null=True, blank=True)
    netbox_missing_since = models.DateTimeField("absent de NetBox depuis", null=True, blank=True)
    archived_at = models.DateTimeField("archivé le", null=True, blank=True)

    # Rapprochement et statut métier
    identification_status = models.CharField(
        "rapprochement", max_length=20,
        choices=Identification.choices, default=Identification.NONE,
    )
    status = models.CharField(
        "statut", max_length=20, choices=Status.choices,
        default=Status.UNMONITORED, db_index=True,
    )

    created_at = models.DateTimeField("créé le", auto_now_add=True)
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        verbose_name = "équipement"
        ordering = ["name", "id"]
        permissions = [
            ("export_devices", "Exporter l'inventaire des équipements"),
        ]
        indexes = [
            models.Index(fields=["site", "status"], name="device_site_status_idx"),
            models.Index(fields=["in_netbox", "status"], name="device_presence_status_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(netbox_id__isnull=False) | Q(source_key__isnull=False),
                name="device_has_identity",
            ),
        ]

    def __str__(self):
        if self.name:
            return self.name
        if self.netbox_id:
            return f"(sans nom, NetBox #{self.netbox_id})"
        return f"(équipement #{self.pk})"

    @property
    def region(self):
        return self.site.region if self.site_id and self.site else None

    @property
    def manufacturer(self):
        return self.device_type.manufacturer if self.device_type_id and self.device_type else None
