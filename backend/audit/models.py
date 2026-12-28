"""Journal d'audit du portail, intervenants, attributions et justifications.

Deux catégories strictement séparées :

A. Connexions et actions sur le portail (AuditEvent) : enregistrées
   réellement, jamais modifiables ni supprimables (protection applicative
   et déclencheur PostgreSQL). Aucun mot de passe, jeton ni terme de
   recherche n'y est enregistré.

B. Connexions aux équipements réseau (LogSource, DeviceAccessEvent) :
   modèles prêts pour de futures sources Syslog, TACACS+ Accounting,
   RADIUS ou autre AAA. Aucune source n'est configurée par défaut ;
   les données de démonstration sont marquées is_demo.

L'auteur des commits Git d'Oxidized n'est jamais considéré comme
l'intervenant : l'attribution d'un changement repose uniquement sur
des journaux de connexion (ChangeAttribution, niveaux de confiance).
"""

from django.conf import settings
from django.db import models
from django.utils import timezone

from configurations.models import ConfigVersion
from core.models import WEEKDAYS, parse_days
from devices.models import Device, Region, Site

# Sources lues dans l'en-tête de la configuration elle-même.
HEADER_SOURCES = {"junos": "Dernier commit Junos", "cisco": "Dernière modification Cisco"}


class ImmutableRecordError(Exception):
    pass


class AuditEvent(models.Model):
    class Action(models.TextChoices):
        LOGIN_SUCCESS = "login_success", "Connexion réussie"
        LOGIN_FAILURE = "login_failure", "Connexion échouée"
        LOGOUT = "logout", "Déconnexion"
        LOCKOUT = "lockout", "Verrouillage du compte"
        VIEW_CONFIG = "view_config", "Consultation d'une configuration"
        VIEW_DIFF = "view_diff", "Consultation d'une comparaison"
        SEARCH_CONFIG = "search_config", "Recherche dans les configurations"
        EXPORT = "export", "Export"
        USER_CREATE = "user_create", "Création de compte"
        USER_UPDATE = "user_update", "Modification de compte"
        PERMISSION_CHANGE = "permission_change", "Modification des permissions"
        PASSWORD_CHANGE = "password_change", "Changement de mot de passe"
        PASSWORD_RESET = "password_reset", "Réinitialisation de mot de passe"
        JUSTIFICATION = "justification", "Justification d'un changement"
        REVIEW_DECISION = "review_decision", "Décision sur une justification"
        SETTINGS_CHANGE = "settings_change", "Modification des paramètres"
        MAINTENANCE_WINDOW = "maintenance_window", "Fenêtre de maintenance"
        ACCESS_DENIED = "access_denied", "Accès refusé"

    class Outcome(models.TextChoices):
        SUCCESS = "success", "Réussite"
        FAILURE = "failure", "Échec"

    CONNECTION_ACTIONS = (Action.LOGIN_SUCCESS, Action.LOGIN_FAILURE, Action.LOGOUT, Action.LOCKOUT)

    occurred_at = models.DateTimeField("date", default=timezone.now, db_index=True)
    action = models.CharField("action", max_length=30, choices=Action.choices, db_index=True)
    outcome = models.CharField("résultat", max_length=10, choices=Outcome.choices, default=Outcome.SUCCESS)
    # Pas de contrainte de clé étrangère : la suppression d'un compte ne
    # modifie jamais le journal (le nom est conservé dans username).
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="compte", null=True, blank=True,
        on_delete=models.DO_NOTHING, db_constraint=False, related_name="+",
    )
    username = models.CharField("identifiant", max_length=150, blank=True)
    role = models.CharField("profil", max_length=50, blank=True)
    ip_address = models.GenericIPAddressField("adresse IP source", null=True, blank=True)
    user_agent = models.CharField("navigateur", max_length=300, blank=True)
    object_type = models.CharField("type d'objet", max_length=50, blank=True)
    object_id = models.CharField("identifiant de l'objet", max_length=64, blank=True)
    object_repr = models.CharField("objet", max_length=255, blank=True)
    message = models.CharField("message", max_length=500, blank=True)
    details = models.JSONField("détails", default=dict, blank=True)

    class Meta:
        verbose_name = "événement d'audit"
        verbose_name_plural = "journal d'audit"
        ordering = ["-occurred_at", "-id"]
        indexes = [
            models.Index(fields=["user", "-occurred_at"], name="audit_user_date_idx"),
            models.Index(fields=["action", "-occurred_at"], name="audit_action_date_idx"),
        ]

    def __str__(self):
        return f"{self.occurred_at:%Y-%m-%d %H:%M:%S} {self.get_action_display()} {self.username}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Un événement d'audit ne peut pas être modifié.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Un événement d'audit ne peut pas être supprimé.")


class LogSource(models.Model):
    """Source de journaux de connexion aux équipements (future intégration)."""

    class Kind(models.TextChoices):
        SYSLOG = "syslog", "Syslog"
        TACACS = "tacacs", "TACACS+ Accounting"
        RADIUS = "radius", "RADIUS"
        OTHER = "other", "Autre source AAA"

    name = models.CharField("nom", max_length=100, unique=True)
    kind = models.CharField("type", max_length=20, choices=Kind.choices)
    description = models.CharField("description", max_length=300, blank=True)
    is_enabled = models.BooleanField("active", default=False)
    is_demo = models.BooleanField("démonstration", default=False)
    last_event_at = models.DateTimeField("dernier événement", null=True, blank=True)
    created_at = models.DateTimeField("créée le", auto_now_add=True)

    class Meta:
        verbose_name = "source de journalisation"
        verbose_name_plural = "sources de journalisation"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.get_kind_display()})"


class Operator(models.Model):
    """Intervenant identifié par ses comptes réseau personnels."""

    suggested = models.BooleanField(default=False)

    display_name = models.CharField("nom affiché", max_length=150)
    team = models.CharField("équipe", max_length=100, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="compte du portail", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="operators",
    )
    is_active = models.BooleanField("actif", default=True)
    is_demo = models.BooleanField("démonstration", default=False)
    created_at = models.DateTimeField("créé le", auto_now_add=True)

    class Meta:
        verbose_name = "intervenant"
        ordering = ["display_name"]

    @property
    def initials(self):
        return "".join(part[0] for part in self.display_name.split()[:2]).upper()

    def __str__(self):
        return self.display_name


class NetworkAccount(models.Model):
    """Compte personnel utilisé pour se connecter aux équipements."""

    username = models.CharField("compte réseau", max_length=150, unique=True)
    operator = models.ForeignKey(
        Operator, verbose_name="intervenant", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="accounts",
    )
    is_demo = models.BooleanField("démonstration", default=False)

    class Meta:
        verbose_name = "compte réseau"
        verbose_name_plural = "comptes réseau"
        ordering = ["username"]

    def __str__(self):
        return self.username


class DeviceAccessEvent(models.Model):
    """Connexion ou commande journalisée sur un équipement."""

    class Kind(models.TextChoices):
        LOGIN_SUCCESS = "login_success", "Connexion réussie"
        LOGIN_FAILURE = "login_failure", "Connexion échouée"
        LOGOUT = "logout", "Déconnexion"
        CONFIG_COMMAND = "config_command", "Commande de configuration"

    source = models.ForeignKey(LogSource, verbose_name="source", on_delete=models.PROTECT,
                               related_name="events")
    external_id = models.CharField("identifiant dans la source", max_length=128)
    occurred_at = models.DateTimeField("date", db_index=True)
    device = models.ForeignKey(Device, verbose_name="équipement", null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="access_events")
    device_name = models.CharField("équipement (source)", max_length=255, blank=True)
    account = models.ForeignKey(NetworkAccount, verbose_name="compte réseau", null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="events")
    account_name = models.CharField("compte réseau (source)", max_length=150, blank=True)
    source_address = models.GenericIPAddressField("adresse d'origine", null=True, blank=True)
    kind = models.CharField("type", max_length=20, choices=Kind.choices, db_index=True)
    summary = models.CharField("résumé (masqué)", max_length=300, blank=True)
    is_demo = models.BooleanField("démonstration", default=False)

    class Meta:
        verbose_name = "connexion à un équipement"
        verbose_name_plural = "connexions aux équipements"
        ordering = ["-occurred_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["source", "external_id"], name="uniq_access_event_per_source"),
        ]
        indexes = [
            models.Index(fields=["device", "occurred_at"], name="access_device_date_idx"),
            models.Index(fields=["account", "-occurred_at"], name="access_account_date_idx"),
        ]

    def __str__(self):
        return f"{self.occurred_at:%Y-%m-%d %H:%M} {self.account_name} {self.get_kind_display()}"


class ChangeAttribution(models.Model):
    """Intervenant présumé d'un changement et niveau de confiance."""

    class Level(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmée"
        CORRELATED = "correlated", "Corrélée"
        EQUIPMENT = "equipment", "Dernier commit équipement identifié"
        CONFLICT = "conflict", "Conflit"
        TO_VERIFY = "to_verify", "À vérifier"
        UNIDENTIFIED = "unidentified", "Non identifiée"

    class Method(models.TextChoices):
        AUTOMATIC = "automatic", "Corrélation automatique"
        MANUAL = "manual", "Saisie manuelle"

    version = models.OneToOneField(ConfigVersion, verbose_name="changement", on_delete=models.CASCADE,
                                   related_name="attribution")
    level = models.CharField("niveau", max_length=20, choices=Level.choices, db_index=True)
    method = models.CharField("méthode", max_length=20, choices=Method.choices, default=Method.AUTOMATIC)
    operator = models.ForeignKey(Operator, verbose_name="intervenant", null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="attributions")
    account_name = models.CharField("compte réseau", max_length=150, blank=True)
    source_kind = models.CharField("source", max_length=20, choices=LogSource.Kind.choices + list(HEADER_SOURCES.items()), blank=True)
    evidence = models.JSONField("éléments de justification", default=list, blank=True)
    events = models.ManyToManyField(DeviceAccessEvent, verbose_name="événements", blank=True,
                                    related_name="attributions")
    intervention_at = models.DateTimeField("heure réelle de l'intervention", null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="saisie par", null=True,
                                   blank=True, on_delete=models.SET_NULL, related_name="+")
    is_demo = models.BooleanField("démonstration", default=False)
    updated_at = models.DateTimeField("mise à jour", auto_now=True)

    class Meta:
        verbose_name = "attribution d'un changement"
        verbose_name_plural = "attributions des changements"

    def __str__(self):
        return f"{self.version_id} : {self.get_level_display()}"


class ChangeReview(models.Model):
    """Justification d'un changement et sa validation."""

    class Status(models.TextChoices):
        TO_JUSTIFY = "to_justify", "À justifier"
        PENDING = "pending", "En attente de validation"
        VALIDATED = "validated", "Validé"
        REJECTED = "rejected", "Rejeté"
        OUT_OF_WINDOW = "out_of_window", "Hors fenêtre"
        NOT_APPLICABLE = "not_applicable", "Non applicable"

    version = models.OneToOneField(ConfigVersion, verbose_name="changement", on_delete=models.CASCADE,
                                   related_name="review")
    status = models.CharField("statut", max_length=20, choices=Status.choices,
                              default=Status.TO_JUSTIFY, db_index=True)
    ticket_reference = models.CharField("référence du ticket", max_length=64, blank=True, db_index=True)
    ticket_system = models.CharField(
        "système de tickets", max_length=30, default="manual",
        help_text="« manual » : référence saisie manuellement (intégration Jira à venir).",
    )
    description = models.TextField("description de l'intervention", max_length=2000, blank=True)
    planned_at = models.DateTimeField("date prévue de maintenance", null=True, blank=True)
    declared_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="déclarant", null=True,
                                    blank=True, on_delete=models.SET_NULL, related_name="+")
    declared_by_name = models.CharField("déclarant (nom)", max_length=150, blank=True)
    declared_at = models.DateTimeField("déclaré le", null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="validé par", null=True,
                                   blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_by_name = models.CharField("validé par (nom)", max_length=150, blank=True)
    decided_at = models.DateTimeField("décision le", null=True, blank=True)
    decision_comment = models.CharField("commentaire de décision", max_length=500, blank=True)
    is_demo = models.BooleanField("démonstration", default=False)
    updated_at = models.DateTimeField("mise à jour", auto_now=True)

    class Meta:
        verbose_name = "justification d'un changement"
        verbose_name_plural = "justifications des changements"
        permissions = [
            ("justify_change", "Justifier un changement"),
            ("validate_change", "Valider ou rejeter une justification"),
        ]

    def __str__(self):
        return f"{self.version_id} : {self.get_status_display()}"


class ChangeReviewTransition(models.Model):
    """Historique des changements de statut d'une justification (non modifiable)."""

    review = models.ForeignKey(ChangeReview, on_delete=models.CASCADE, related_name="transitions")
    from_status = models.CharField("statut précédent", max_length=20, choices=ChangeReview.Status.choices)
    to_status = models.CharField("nouveau statut", max_length=20, choices=ChangeReview.Status.choices)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="+")
    username = models.CharField("par", max_length=150, blank=True)
    occurred_at = models.DateTimeField("date", default=timezone.now)
    comment = models.CharField("commentaire", max_length=500, blank=True)

    class Meta:
        verbose_name = "changement de statut"
        verbose_name_plural = "changements de statut"
        ordering = ["occurred_at", "id"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("L'historique des statuts ne peut pas être modifié.")
        super().save(*args, **kwargs)


class MaintenanceWindow(models.Model):
    """Fenêtre de maintenance récurrente (heure locale du portail).

    Portée : un site, une région ou l'ensemble du parc (aucun des deux).
    Une fenêtre dont la fin précède le début s'étend sur le lendemain.
    """

    name = models.CharField("nom", max_length=150)
    region = models.ForeignKey(Region, verbose_name="région", null=True, blank=True,
                               on_delete=models.CASCADE, related_name="maintenance_windows")
    site = models.ForeignKey(Site, verbose_name="site", null=True, blank=True,
                             on_delete=models.CASCADE, related_name="maintenance_windows")
    weekdays = models.CharField("jours", max_length=20, default="0,1,2,3,4,5,6")
    start_time = models.TimeField("début")
    end_time = models.TimeField("fin")
    valid_from = models.DateField("valable à partir du", null=True, blank=True)
    valid_until = models.DateField("valable jusqu'au", null=True, blank=True)
    is_active = models.BooleanField("active", default=True)
    description = models.CharField("description", max_length=300, blank=True)
    created_at = models.DateTimeField("créée le", auto_now_add=True)

    class Meta:
        verbose_name = "fenêtre de maintenance"
        verbose_name_plural = "fenêtres de maintenance"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def scope_label(self):
        if self.site_id:
            return f"Site {self.site}"
        if self.region_id:
            return f"Région {self.region}"
        return "Tout le parc"

    @property
    def days(self):
        return parse_days(self.weekdays)

    @property
    def days_label(self):
        days = self.days
        if len(days) == 7:
            return "Tous les jours"
        names = dict(WEEKDAYS)
        return ", ".join(names[d][:3] + "." for d in sorted(days)) or "Aucun jour"

    def covers(self, moment):
        """Vrai si la date (UTC) tombe dans la fenêtre (heure locale)."""
        local = timezone.localtime(moment)
        day = local.date()
        if self.valid_from and day < self.valid_from:
            return False
        if self.valid_until and day > self.valid_until:
            return False
        now_t = local.time()
        if self.start_time < self.end_time:
            return local.weekday() in self.days and self.start_time <= now_t < self.end_time
        # Fenêtre de nuit : début le jour J, fin le lendemain.
        if now_t >= self.start_time:
            return local.weekday() in self.days
        if now_t < self.end_time:
            return (local.weekday() - 1) % 7 in self.days
        return False


class CommitObservation(models.Model):
    """Preuve indépendante de la décision humaine, une lecture par version."""

    @property
    def label(self):
        return HEADER_SOURCES.get(self.source, "En-tête de l’équipement")

    version = models.OneToOneField(ConfigVersion, on_delete=models.CASCADE, related_name="observation")
    source = models.CharField(max_length=20, default="junos")
    proof = models.CharField(max_length=32, default="last_commit")
    original = models.CharField(max_length=150, blank=True)
    at = models.DateTimeField(null=True)
    zone = models.CharField(max_length=16, default="UTC")
    state = models.CharField(max_length=24)
    recorded_at = models.DateTimeField(auto_now_add=True)

    @property
    def delay(self):
        if self.at and self.at <= self.version.committed_at:
            return self.version.committed_at - self.at
