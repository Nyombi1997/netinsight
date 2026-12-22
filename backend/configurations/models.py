"""Métadonnées de l'historique Git des configurations.

Seules les métadonnées sont enregistrées : hash, chemin, date, lignes
ajoutées et supprimées. Le contenu des configurations n'est JAMAIS
stocké en base.

Un fichier est identifié par son chemin. Un renommage Git crée (ou
réactive) le fichier de destination et le relie au fichier d'origine
(renamed_from), ce qui permet de reconstituer l'historique complet
d'un équipement renommé.
"""

from django.db import models

from devices.models import Device
from integrations.models import OxidizedNode


class GitCommit(models.Model):
    hash = models.CharField("hash", max_length=64, unique=True)
    committed_at = models.DateTimeField("date du commit", db_index=True)
    parent_hash = models.CharField("commit parent", max_length=64, blank=True)
    files_changed = models.PositiveIntegerField("fichiers modifiés", default=0)
    is_reachable = models.BooleanField(
        "accessible", default=True,
        help_text="Faux si le commit n'est plus dans l'historique (historique réécrit).",
    )
    imported_at = models.DateTimeField("importé le", auto_now_add=True)

    class Meta:
        verbose_name = "commit Git"
        verbose_name_plural = "commits Git"
        ordering = ["-committed_at"]

    def __str__(self):
        return self.hash[:12]


class ConfigFile(models.Model):
    path = models.CharField("chemin", max_length=500, unique=True)
    node = models.ForeignKey(
        OxidizedNode, verbose_name="source Oxidized", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="config_files",
    )
    renamed_from = models.ForeignKey(
        "self", verbose_name="renommé depuis", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="renamed_to",
    )
    is_present = models.BooleanField("présent dans la révision courante", default=True, db_index=True)
    deleted_at = models.DateTimeField("supprimé le", null=True, blank=True)
    first_commit_at = models.DateTimeField("premier commit", null=True, blank=True)
    last_commit_at = models.DateTimeField("dernier commit", null=True, blank=True, db_index=True)
    version_count = models.PositiveIntegerField("versions", default=0)
    lines_added_total = models.PositiveBigIntegerField("lignes ajoutées", default=0)
    lines_removed_total = models.PositiveBigIntegerField("lignes supprimées", default=0)

    class Meta:
        verbose_name = "fichier de configuration"
        verbose_name_plural = "fichiers de configuration"
        ordering = ["path"]

    def __str__(self):
        return self.path

    def lineage(self, limit=50):
        """Ce fichier puis ses prédécesseurs (renommages), sans boucle."""
        seen, current = [], self
        while current is not None and current.pk not in {f.pk for f in seen} and len(seen) < limit:
            seen.append(current)
            current = current.renamed_from
        return seen


class ConfigVersion(models.Model):
    class ChangeType(models.TextChoices):
        ADDED = "added", "Ajout"
        MODIFIED = "modified", "Modification"
        DELETED = "deleted", "Suppression"
        RENAMED = "renamed", "Renommage"

    config_file = models.ForeignKey(
        ConfigFile, verbose_name="fichier", on_delete=models.PROTECT, related_name="versions",
    )
    commit = models.ForeignKey(
        GitCommit, verbose_name="commit", on_delete=models.PROTECT, related_name="versions",
    )
    committed_at = models.DateTimeField("date", db_index=True)
    change_type = models.CharField("changement", max_length=20, choices=ChangeType.choices)
    lines_added = models.PositiveIntegerField("lignes ajoutées", default=0)
    lines_removed = models.PositiveIntegerField("lignes supprimées", default=0)
    is_binary = models.BooleanField("binaire", default=False)
    previous_path = models.CharField("chemin précédent", max_length=500, blank=True)
    previous_version = models.ForeignKey(
        "self", verbose_name="version précédente", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    previous_commit_hash = models.CharField("commit précédent", max_length=64, blank=True)
    # Équipement auquel l'historique est rattaché (renseigné par la
    # consolidation, y compris pour les anciens noms d'un équipement renommé).
    device = models.ForeignKey(
        Device, verbose_name="équipement", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="config_versions",
    )

    class Meta:
        verbose_name = "version de configuration"
        verbose_name_plural = "versions de configuration"
        ordering = ["-committed_at", "-id"]
        permissions = [
            ("view_config_content", "Consulter les configurations masquées"),
            ("compare_versions", "Comparer les versions de configuration"),
            ("search_config", "Rechercher dans les configurations masquées"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["config_file", "commit"], name="uniq_version_per_file_commit"),
        ]
        indexes = [
            models.Index(fields=["config_file", "-committed_at"], name="version_file_date_idx"),
            models.Index(fields=["device", "-committed_at"], name="version_device_date_idx"),
        ]

    def __str__(self):
        return f"{self.config_file} @ {self.commit}"

    @property
    def short_hash(self):
        return self.commit.hash[:10] if self.commit_id else ""


class ChangeStatistic(models.Model):
    """Agrégat quotidien des changements par fichier (jour local du portail)."""

    config_file = models.ForeignKey(
        ConfigFile, verbose_name="fichier", on_delete=models.CASCADE, related_name="daily_stats",
    )
    day = models.DateField("jour", db_index=True)
    versions = models.PositiveIntegerField("versions", default=0)
    lines_added = models.PositiveIntegerField("lignes ajoutées", default=0)
    lines_removed = models.PositiveIntegerField("lignes supprimées", default=0)

    class Meta:
        verbose_name = "statistique de changements"
        verbose_name_plural = "statistiques de changements"
        ordering = ["-day"]
        constraints = [
            models.UniqueConstraint(fields=["config_file", "day"], name="uniq_stat_per_file_day"),
        ]

    def __str__(self):
        return f"{self.config_file} {self.day}"
