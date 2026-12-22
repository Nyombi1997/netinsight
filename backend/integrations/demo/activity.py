"""Activité fictive de démonstration : journaux d'accès, attributions, justifications.

Utilisé uniquement par `seed_demo` (mode démonstration autorisé). Toutes les
lignes créées portent is_demo=True, les intervenants sont des agents
fictifs nommés « Agent démo … » et les tickets sont préfixés DEMO-.

Reproductible : chaque événement dérive d'une graine calculée à partir du
hash du commit et du chemin du fichier (stables d'une reconstruction à
l'autre du dépôt de démonstration). Idempotent : identifiants externes
déterministes, get_or_create partout, rien n'est recréé à la seconde
exécution.

Les connexions au portail (AuditEvent) ne sont jamais simulées : le
journal d'audit ne contient que des événements réels.
"""

import hashlib
import random
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from audit.attribution import correlate
from audit.models import (ChangeReview, ChangeReviewTransition, DeviceAccessEvent, LogSource, MaintenanceWindow,
                          NetworkAccount, Operator)
from configurations.models import ConfigVersion

K = DeviceAccessEvent.Kind
S = ChangeReview.Status

AGENTS = [
    ("Agent démo Alpha", "NOC", "demo.alpha"),
    ("Agent démo Bravo", "NOC", "demo.bravo"),
    ("Agent démo Charlie", "Ingénierie IP", "demo.charlie"),
    ("Agent démo Delta", "Ingénierie IP", "demo.delta"),
    ("Agent démo Echo", "Transmission", "demo.echo"),
    ("Agent démo Foxtrot", "Support N2", "demo.foxtrot"),
]
# Chaque agent intervient de préférence sur certaines régions (codes du jeu de démonstration).
AGENT_REGIONS = {
    "demo.alpha": ("ATL", "BOR"), "demo.bravo": ("COB", "DEL"), "demo.charlie": ("ATL", "EME", "FJO"),
    "demo.delta": ("BOR", "COB"), "demo.echo": ("DEL", "EME"), "demo.foxtrot": ("FJO", "ATL"),
}
SOURCES = [
    ("TACACS+ (démonstration)", LogSource.Kind.TACACS, "Journal TACACS+ Accounting fictif."),
    ("Syslog (démonstration)", LogSource.Kind.SYSLOG, "Messages Syslog fictifs (connexions SSH)."),
]
WINDOW_NAME = "Maintenance nocturne (démonstration)"
CHANGE_KINDS = ["VLAN", "description d'interface", "débit", "état d'interface", "service client", "liste d'accès"]


def _rng(*parts):
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()
    return random.Random(int(digest[:16], 16)), digest


def _region_code(device):
    site = device.site
    region = site.region if site else None
    return (region.slug or "").upper()[:3] if region else ""


@transaction.atomic
def seed_activity():
    sources = {}
    for name, kind, description in SOURCES:
        source, _ = LogSource.objects.get_or_create(
            name=name, defaults={"kind": kind, "description": description, "is_enabled": True, "is_demo": True})
        sources[kind] = source
    accounts = {}
    for display, team, username in AGENTS:
        operator, _ = Operator.objects.get_or_create(display_name=display, is_demo=True, defaults={"team": team})
        account, _ = NetworkAccount.objects.get_or_create(username=username,
                                                          defaults={"operator": operator, "is_demo": True})
        accounts[username] = account
    MaintenanceWindow.objects.get_or_create(
        name=WINDOW_NAME,
        defaults={"weekdays": "0,1,2,3,4,5,6", "start_time": "22:00", "end_time": "05:00", "is_active": True,
                  "description": "Fenêtre fictive du jeu de démonstration."})

    versions = (ConfigVersion.objects.filter(commit__is_reachable=True, device__isnull=False)
                .exclude(change_type=ConfigVersion.ChangeType.DELETED)
                .select_related("commit", "config_file", "device", "device__site", "device__site__region")
                .order_by("committed_at", "id"))
    usernames = [a[2] for a in AGENTS]
    created_events = 0
    review_plan = []
    for version in versions:
        rng, digest = _rng(version.commit.hash, version.config_file.path)
        device = version.device
        code = _region_code(device)
        local = [u for u in usernames if code in AGENT_REGIONS[u]] or usernames
        # Préférences de quart simulées, sans exclure les astreintes.
        shift = timezone.localtime(version.committed_at).hour // 8
        preferred = [u for u in local if usernames.index(u) % 3 == shift]
        primary = rng.choice(preferred or local)
        scenario = rng.random()
        events = []
        login_at = version.committed_at - timedelta(minutes=rng.randint(25, 110))
        if scenario < 0.55:  # commande journalisée : attribution confirmée
            events.append((K.LOGIN_SUCCESS, primary, login_at, "Ouverture de session SSH", sources[LogSource.Kind.SYSLOG]))
            command_at = login_at + timedelta(minutes=rng.randint(2, 20), seconds=rng.randint(0, 59))
            events.append((K.CONFIG_COMMAND, primary, command_at,
                           f"Mode configuration : {rng.choice(CHANGE_KINDS)} (commandes masquées)",
                           sources[LogSource.Kind.TACACS]))
            events.append((K.LOGOUT, primary, command_at + timedelta(minutes=rng.randint(1, 8)),
                           "Fermeture de session", sources[LogSource.Kind.SYSLOG]))
        elif scenario < 0.72:  # session seule : attribution corrélée
            events.append((K.LOGIN_SUCCESS, primary, login_at, "Ouverture de session SSH", sources[LogSource.Kind.SYSLOG]))
        elif scenario < 0.82:  # deux comptes : attribution à vérifier
            other = rng.choice([u for u in usernames if u != primary])
            events.append((K.LOGIN_SUCCESS, primary, login_at, "Ouverture de session SSH", sources[LogSource.Kind.SYSLOG]))
            events.append((K.LOGIN_SUCCESS, other, login_at + timedelta(minutes=rng.randint(3, 15)),
                           "Ouverture de session SSH", sources[LogSource.Kind.SYSLOG]))
        # au-delà : aucun événement, le changement reste non identifié
        if rng.random() < 0.18:  # tentative échouée avant l'intervention
            events.append((K.LOGIN_FAILURE, rng.choice(usernames), login_at - timedelta(minutes=rng.randint(1, 9)),
                           "Échec d'authentification", sources[LogSource.Kind.TACACS]))
        for index, (kind, username, moment, summary, source) in enumerate(events):
            _, created = DeviceAccessEvent.objects.get_or_create(
                source=source, external_id=f"demo-{digest[:24]}-{index}",
                defaults={"occurred_at": moment, "device": device, "device_name": device.name,
                          "account": accounts[username], "account_name": username,
                          "source_address": f"198.51.100.{200 + usernames.index(username)}",
                          "kind": kind, "summary": summary, "is_demo": True})
            created_events += created
        review_plan.append((version, rng.random(), rng.randint(1000, 9999), accounts[primary].operator.display_name))

    for source in sources.values():
        last = DeviceAccessEvent.objects.filter(source=source).order_by("-occurred_at").first()
        if last and source.last_event_at != last.occurred_at:
            source.last_event_at = last.occurred_at
            source.save(update_fields=["last_event_at"])

    attribution = correlate(is_demo=True)
    reviews = _seed_reviews(review_plan)
    return {"evenements_crees": created_events, "attributions": attribution, "justifications_creees": reviews}


def _seed_reviews(plan):
    """Justifications fictives réparties sur tous les statuts (créées une seule fois)."""
    created = 0
    for version, draw, number, declarant in plan:
        if draw >= 0.65:
            continue  # reste « à justifier »
        if ChangeReview.objects.filter(version=version).exists():
            continue
        ticket = f"DEMO-CHG-{number}"
        declared_at = version.committed_at + timedelta(hours=2)
        decided_at = declared_at + timedelta(hours=5)
        if draw < 0.30:
            final = S.VALIDATED
        elif draw < 0.42:
            final = S.PENDING
        elif draw < 0.50:
            final = S.REJECTED
        elif draw < 0.58:
            final = S.OUT_OF_WINDOW
        else:
            final = S.NOT_APPLICABLE
        review = ChangeReview.objects.create(
            version=version, status=final, is_demo=True,
            ticket_reference="" if final == S.NOT_APPLICABLE else ticket, ticket_system="manual",
            description=("Changement fictif de démonstration : " +
                         ("intervention planifiée." if final != S.NOT_APPLICABLE else "sauvegarde technique sans impact.")),
            declared_by_name="" if final == S.NOT_APPLICABLE else declarant,
            declared_at=None if final == S.NOT_APPLICABLE else declared_at,
            decided_by_name="" if final == S.PENDING else "Superviseur démo",
            decided_at=None if final == S.PENDING else decided_at,
            decision_comment="Ticket introuvable dans le planning (fictif)." if final == S.REJECTED else "")
        if final == S.NOT_APPLICABLE:
            steps = [(S.TO_JUSTIFY, S.NOT_APPLICABLE, "Superviseur démo", decided_at)]
        else:
            steps = [(S.TO_JUSTIFY, S.PENDING, declarant, declared_at)]
            if final != S.PENDING:
                steps.append((S.PENDING, final, "Superviseur démo", decided_at))
        for old, new, who, when in steps:
            ChangeReviewTransition.objects.create(review=review, from_status=old, to_status=new, username=who,
                                                  occurred_at=when, comment=review.decision_comment if new == final else "")
        created += 1
    return created
