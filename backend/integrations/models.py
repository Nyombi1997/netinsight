"""Sources de collecte, correspondances et suivi des synchronisations.

Aucun contenu de configuration ni aucune variable Oxidized (vars) n'est
enregistré. Les messages d'erreur sont nettoyés avant enregistrement
(core.security.sanitize_error).
"""

from django.db import models
from django.db.models import Q

from devices.models import Device


class Source(models.TextChoices):
    NETBOX = "netbox", "NetBox"
    OXIDIZED = "oxidized", "Oxidized"
    GIT = "git", "Git"
    MATCHING = "matching", "Rapprochement"


class OxidizedNode(models.Model):
    """Source de collecte déclarée dans Oxidized (nodes.json)."""

    class CollectionStatus(models.TextChoices):
        SUCCESS = "success", "Succès"
        FAILURE = "failure", "Échec"
        PENDING = "pending", "En attente"
        UNKNOWN = "unknown", "Statut inconnu"

    full_name = models.CharField("nom complet", max_length=300, unique=True)
    name = models.CharField("nom", max_length=255, db_index=True)
    normalized_name = models.CharField("nom normalisé", max_length=255, db_index=True)
    group = models.CharField("groupe", max_length=100, blank=True)
    ip = models.GenericIPAddressField("IP de collecte", null=True, blank=True, db_index=True)
    model = models.CharField("modèle Oxidized", max_length=100, blank=True)

    is_present = models.BooleanField("présent dans Oxidized", default=True, db_index=True)
    first_seen_at = models.DateTimeField("première observation")
    last_seen_at = models.DateTimeField("dernière observation")
    missing_since = models.DateTimeField("absent depuis", null=True, blank=True)

    collection_status = models.CharField(
        "statut de collecte", max_length=20,
        choices=CollectionStatus.choices, default=CollectionStatus.PENDING,
    )
    last_attempt_at = models.DateTimeField("dernière tentative", null=True, blank=True)
    last_attempt_status = models.CharField("statut Oxidized brut", max_length=50, blank=True)
    last_success_at = models.DateTimeField("dernière réussite connue", null=True, blank=True)
    last_failure_at = models.DateTimeField("dernier échec", null=True, blank=True)
    last_duration = models.FloatField("durée (s)", null=True, blank=True)

    class Meta:
        verbose_name = "source de collecte Oxidized"
        verbose_name_plural = "sources de collecte Oxidized"
        ordering = ["name"]

    def __str__(self):
        return self.full_name


class CollectionResult(models.Model):
    """Tentative de collecte observée dans Oxidized (une seule fois)."""

    class Outcome(models.TextChoices):
        SUCCESS = "success", "Succès"
        FAILURE = "failure", "Échec"
        UNKNOWN = "unknown", "Inconnu"

    node = models.ForeignKey(
        OxidizedNode, verbose_name="source", on_delete=models.PROTECT,
        related_name="collection_results",
    )
    attempt_at = models.DateTimeField("tentative")
    started_at = models.DateTimeField("début", null=True, blank=True)
    ended_at = models.DateTimeField("fin", null=True, blank=True)
    duration = models.FloatField("durée (s)", null=True, blank=True)
    raw_status = models.CharField("statut Oxidized", max_length=50)
    outcome = models.CharField("résultat", max_length=20, choices=Outcome.choices)
    observed_at = models.DateTimeField("observé le")

    class Meta:
        verbose_name = "résultat de collecte"
        verbose_name_plural = "résultats de collecte"
        ordering = ["-attempt_at"]
        constraints = [
            models.UniqueConstraint(fields=["node", "attempt_at"], name="uniq_collection_attempt"),
        ]
        indexes = [
            models.Index(fields=["outcome", "-attempt_at"], name="collection_outcome_idx"),
        ]

    def __str__(self):
        return f"{self.node} {self.attempt_at:%Y-%m-%d %H:%M} {self.raw_status}"


class SourceMatch(models.Model):
    """Correspondance entre une source Oxidized et un équipement.

    Une source est associée à au plus un équipement (OneToOne) et un
    équipement à au plus une source active (contrainte partielle) :
    un historique ne peut pas être attribué à plusieurs équipements.
    Les cas ambigus conservent leurs candidats sans association.
    """

    class Method(models.TextChoices):
        EXACT_NAME = "exact_name", "Nom exact"
        NORMALIZED_NAME = "normalized_name", "Nom normalisé"
        NAME_IP = "name_ip", "Nom et IP"
        IP_ONLY = "ip_only", "IP seule"
        PREVIOUS = "previous", "Association précédente conservée"
        MANUAL = "manual", "Manuelle"
        NONE = "none", "Aucune"

    class Status(models.TextChoices):
        AUTO = "auto", "Association automatique"
        CONTROLLED = "controlled", "Association contrôlée"
        WARNING = "warning", "Associé avec anomalie"
        TO_VERIFY = "to_verify", "Validation manuelle nécessaire"
        AMBIGUOUS = "ambiguous", "Correspondance ambiguë"
        CONFLICT = "conflict", "Conflit d'identification"
        UNREFERENCED = "unreferenced", "Absent de NetBox"
        MANUAL = "manual", "Association manuelle"

    LINKED_STATUSES = (Status.AUTO, Status.CONTROLLED, Status.WARNING, Status.MANUAL)

    node = models.OneToOneField(
        OxidizedNode, verbose_name="source", on_delete=models.CASCADE, related_name="match",
    )
    device = models.ForeignKey(
        Device, verbose_name="équipement", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="source_matches",
    )
    candidates = models.ManyToManyField(
        Device, verbose_name="candidats", blank=True, related_name="candidate_matches",
    )
    method = models.CharField("méthode", max_length=20, choices=Method.choices, default=Method.NONE)
    status = models.CharField("statut", max_length=20, choices=Status.choices, db_index=True)
    is_active = models.BooleanField("active", default=True)
    is_manual = models.BooleanField(
        "décision manuelle", default=False,
        help_text="Une décision manuelle n'est jamais modifiée par la synchronisation.",
    )
    detail = models.CharField("détail", max_length=500, blank=True)
    created_at = models.DateTimeField("créée le", auto_now_add=True)
    updated_at = models.DateTimeField("modifiée le", auto_now=True)

    class Meta:
        verbose_name = "correspondance entre sources"
        verbose_name_plural = "correspondances entre sources"
        ordering = ["node__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["device"],
                condition=Q(is_active=True, device__isnull=False),
                name="uniq_active_match_per_device",
            ),
        ]

    def __str__(self):
        return f"{self.node} -> {self.device or '-'} ({self.get_status_display()})"


class SourceState(models.Model):
    """Dernier état connu de chaque source (fraîcheur, curseur Git)."""

    source = models.CharField("source", max_length=20, choices=Source.choices, unique=True)
    last_attempt_at = models.DateTimeField("dernière tentative", null=True, blank=True)
    last_success_at = models.DateTimeField("dernière réussite", null=True, blank=True)
    last_status = models.CharField("dernier statut", max_length=20, blank=True)
    last_error = models.CharField("dernière erreur", max_length=500, blank=True)
    consecutive_failures = models.PositiveIntegerField("échecs consécutifs", default=0)
    cursor = models.CharField(
        "curseur", max_length=64, blank=True,
        help_text="Git : dernier commit importé.",
    )

    class Meta:
        verbose_name = "état d'une source"
        verbose_name_plural = "états des sources"
        ordering = ["source"]

    def __str__(self):
        return self.get_source_display()


class SyncRun(models.Model):
    """Exécution réelle de la synchronisation (les dry-run ne sont pas enregistrés)."""

    class Status(models.TextChoices):
        RUNNING = "running", "En cours"
        SUCCESS = "success", "Réussie"
        PARTIAL = "partial", "Partielle"
        FAILED = "failed", "Échouée"
        INTERRUPTED = "interrupted", "Interrompue"

    class Trigger(models.TextChoices):
        MANUAL = "manual", "Manuelle"
        SCHEDULED = "scheduled", "Planifiée"
        DEMO = "demo", "Démonstration"

    started_at = models.DateTimeField("début", db_index=True)
    finished_at = models.DateTimeField("fin", null=True, blank=True)
    status = models.CharField("statut", max_length=20, choices=Status.choices, default=Status.RUNNING)
    sources = models.CharField("sources", max_length=100)
    full = models.BooleanField("complète", default=False)
    trigger = models.CharField("déclenchement", max_length=20, choices=Trigger.choices, default=Trigger.MANUAL)
    is_demo = models.BooleanField("démonstration", default=False)
    analysed = models.PositiveIntegerField("analysés", default=0)
    created = models.PositiveIntegerField("créés", default=0)
    updated = models.PositiveIntegerField("modifiés", default=0)
    unchanged = models.PositiveIntegerField("inchangés", default=0)
    anomalies = models.PositiveIntegerField("anomalies ouvertes", default=0)
    error_message = models.TextField("erreurs", blank=True)

    class Meta:
        verbose_name = "exécution de synchronisation"
        verbose_name_plural = "exécutions de synchronisation"
        ordering = ["-started_at"]

    def __str__(self):
        return f"Synchronisation #{self.pk} ({self.get_status_display()})"

    @property
    def duration(self):
        if self.finished_at and self.started_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None


class SyncStep(models.Model):
    class Status(models.TextChoices):
        SUCCESS = "success", "Réussie"
        PARTIAL = "partial", "Partielle"
        FAILED = "failed", "Échouée"
        SKIPPED = "skipped", "Non exécutée"

    run = models.ForeignKey(SyncRun, on_delete=models.CASCADE, related_name="steps")
    source = models.CharField("source", max_length=20, choices=Source.choices)
    status = models.CharField("statut", max_length=20, choices=Status.choices)
    started_at = models.DateTimeField("début")
    finished_at = models.DateTimeField("fin", null=True, blank=True)
    analysed = models.PositiveIntegerField("analysés", default=0)
    created = models.PositiveIntegerField("créés", default=0)
    updated = models.PositiveIntegerField("modifiés", default=0)
    unchanged = models.PositiveIntegerField("inchangés", default=0)
    anomalies = models.PositiveIntegerField("anomalies", default=0)
    error_message = models.CharField("erreur", max_length=500, blank=True)
    details = models.JSONField("détails", default=dict, blank=True)

    class Meta:
        verbose_name = "étape de synchronisation"
        verbose_name_plural = "étapes de synchronisation"
        ordering = ["run", "started_at"]
        constraints = [
            models.UniqueConstraint(fields=["run", "source"], name="uniq_step_per_run_source"),
        ]

    def __str__(self):
        return f"{self.get_source_display()} ({self.get_status_display()})"

    @property
    def duration(self):
        if self.finished_at and self.started_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None


class SyncAnomaly(models.Model):
    """Anomalie détectée par la synchronisation, dédoublonnée par empreinte."""

    class Kind(models.TextChoices):
        SOURCE_UNAVAILABLE = "source_unavailable", "Source indisponible"
        INCOMPLETE_DATA = "incomplete_data", "Données incomplètes"
        MASS_REMOVAL_BLOCKED = "mass_removal_blocked", "Retrait massif bloqué"
        DUPLICATE_NAME = "duplicate_name", "Nom en doublon"
        DUPLICATE_IP = "duplicate_ip", "Adresse IP en doublon"
        UNKNOWN_STATUS = "unknown_status", "Statut de collecte inconnu"
        NORMALIZED_MATCH = "normalized_match", "Association par nom normalisé"
        NAME_IP_MATCH = "name_ip_match", "Association par nom et IP"
        IP_ONLY_MATCH = "ip_only_match", "IP identique, nom différent"
        NAME_IP_CONFLICT = "name_ip_conflict", "Conflit nom / IP"
        AMBIGUOUS_MATCH = "ambiguous_match", "Correspondance ambiguë"
        RENAMED_DEVICE = "renamed_device", "Renommage à vérifier"
        UNREFERENCED = "unreferenced", "Source absente de NetBox"
        MISSING_CONFIG = "missing_config", "Équipement sans configuration"
        ORPHAN_HISTORY = "orphan_history", "Historique orphelin"
        AMBIGUOUS_FILE = "ambiguous_file", "Fichier Git ambigu"
        INVALID_PATH = "invalid_path", "Chemin Git invalide"
        HISTORY_REWRITTEN = "history_rewritten", "Historique Git réécrit"

    class Severity(models.TextChoices):
        INFO = "info", "Information"
        WARNING = "warning", "Avertissement"
        ERROR = "error", "Erreur"

    fingerprint = models.CharField("empreinte", max_length=300, unique=True)
    kind = models.CharField("type", max_length=30, choices=Kind.choices, db_index=True)
    severity = models.CharField("gravité", max_length=10, choices=Severity.choices)
    stage = models.CharField("étape", max_length=20, choices=Source.choices)
    message = models.CharField("message", max_length=500)
    device = models.ForeignKey(
        Device, verbose_name="équipement", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="anomalies",
    )
    node = models.ForeignKey(
        OxidizedNode, verbose_name="source Oxidized", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="anomalies",
    )
    config_path = models.CharField("fichier Git", max_length=500, blank=True)
    is_open = models.BooleanField("ouverte", default=True, db_index=True)
    first_seen_at = models.DateTimeField("première détection")
    last_seen_at = models.DateTimeField("dernière détection")
    resolved_at = models.DateTimeField("résolue le", null=True, blank=True)
    occurrences = models.PositiveIntegerField("occurrences", default=1)
    last_run = models.ForeignKey(
        SyncRun, verbose_name="dernière exécution", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        verbose_name = "anomalie de synchronisation"
        verbose_name_plural = "anomalies de synchronisation"
        ordering = ["-is_open", "-last_seen_at"]
        indexes = [
            models.Index(fields=["is_open", "stage"], name="anomaly_open_stage_idx"),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} : {self.message}"
