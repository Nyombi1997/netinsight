from django.db import models
from django.core.exceptions import ValidationError


def rate(label):
    return models.BigIntegerField(label, null=True, blank=True)


class Rule(models.Model):
    prefix = models.CharField("Préfixe exact de description", max_length=60, unique=True)
    category = models.CharField("Type de service", max_length=60, default="Non identifié")
    threshold = rate("Seuil absolu (bps)")
    percent = models.PositiveIntegerField("Seuil relatif (%)", null=True, blank=True)
    justification = models.BooleanField("Signaler les baisses sans justification", default=False)
    window = models.BooleanField("Contrôler les fenêtres de maintenance", default=False)
    attribution = models.BooleanField("Signaler une attribution non confirmée", default=False)
    ticket = models.BooleanField("Signaler les hausses sans ticket", default=False)

    class Meta:
        verbose_name = "règle de capacité"


class Binding(models.Model):
    device = models.ForeignKey("devices.Device", on_delete=models.PROTECT)
    interface = models.CharField(max_length=160)
    customer = models.CharField("Identifiant client", max_length=80)
    name = models.CharField("Nom du client", max_length=100)
    service = models.CharField("Identifiant global du service", max_length=80, db_index=True)
    category = models.CharField("Type commercial", max_length=60, default="Non identifié")
    technology = models.CharField("Technologie", max_length=60, blank=True)
    area = models.CharField("Zone client", max_length=80, blank=True)
    reference = models.CharField("Référence validée", max_length=10, choices=[
        ("sym", "Symétrique"), ("rx", "Entrée"), ("tx", "Sortie"),
        ("backup", "Secours ou membre"), ("internal", "Infrastructure interne")])
    physical = rate("Vitesse physique (bps)")
    contract = rate("Contrat (bps)")
    start = models.DateTimeField("Début de validité", null=True, blank=True)
    end = models.DateTimeField("Fin exclusive", null=True, blank=True)
    terminated = models.BooleanField("Résiliation confirmée à la fin", default=False)

    def clean(self):
        if self.end and self.start and self.end <= self.start:
            raise ValidationError("La fin doit suivre le début.")
        if self.terminated and not self.end:
            raise ValidationError("Une résiliation exige une date de fin.")
        if any(n is not None and n <= 0 for n in (self.physical, self.contract)):
            raise ValidationError("Un débit renseigné doit être positif.")
        if Binding.objects.filter(service=self.service).exclude(pk=self.pk).exclude(customer=self.customer).exists():
            raise ValidationError("Ce service appartient déjà à un autre client.")

    class Meta:
        verbose_name = "correspondance validée"
        indexes = [models.Index(fields=["device", "interface"])]


class Scan(models.Model):
    version = models.OneToOneField("configurations.ConfigVersion", on_delete=models.CASCADE)
    parser = models.CharField(max_length=32)
    issue = models.CharField(max_length=120, blank=True)
    imported = models.DateTimeField(auto_now=True)

    class Meta:
        permissions = [
            ("identities", "Voir les identités clients"),
            ("details", "Voir les capacités détaillées"),
            ("export", "Exporter les capacités"),
            ("validate", "Valider les correspondances"),
            ("rules", "Gérer les règles de capacité"),
        ]


class Point(models.Model):
    scan = models.ForeignKey(Scan, on_delete=models.CASCADE)
    device = models.ForeignKey("devices.Device", on_delete=models.PROTECT)
    at = models.DateTimeField(db_index=True)
    key = models.CharField(max_length=220)
    interface = models.CharField(max_length=160)
    customer = models.CharField(max_length=80, blank=True)
    name = models.CharField(max_length=100, blank=True)
    service = models.CharField(max_length=80, blank=True)
    category = models.CharField(max_length=60)
    policy = models.CharField(max_length=200, blank=True)
    previous_policy = models.CharField(max_length=200, blank=True)
    rx = rate("Entrée")
    tx = rate("Sortie")
    before = rate("Avant")
    value = rate("Confirmé")
    delta = rate("Mouvement")
    facts = models.JSONField(default=dict)
    operation = models.CharField(max_length=60, db_index=True)
    issue = models.CharField(max_length=180, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["scan", "key"], name="capacity_once")]
        indexes = [models.Index(fields=["key", "-at", "-id"]), models.Index(fields=["device", "at"])]
