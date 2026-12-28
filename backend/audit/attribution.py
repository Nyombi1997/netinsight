"""Corrélation des changements avec les connexions journalisées aux équipements.

Niveaux :
- Confirmée : preuve liée à la version fictive ou validation manuelle ;
- Corrélée : session ou commandes d’un seul compte dans la fenêtre,
  sans preuve directe ;
- À vérifier : plusieurs comptes candidats ;
- aucune ligne n'est créée sans événement : l'interface affiche alors
  « Non identifiée » (sources actives) ou « Source de journalisation non
  configurée » (aucune source).

L'auteur des commits Git d'Oxidized et le dernier utilisateur connecté au
portail ne sont jamais utilisés. Les attributions manuelles ne sont
jamais modifiées automatiquement.
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from operator import attrgetter
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from configurations.models import ConfigVersion
from core.models import PortalSetting

from .models import ChangeAttribution, DeviceAccessEvent, LogSource

L = ChangeAttribution.Level
K = DeviceAccessEvent.Kind


def _fmt(moment):
    return timezone.localtime(moment).strftime("%d/%m/%Y %H:%M:%S")


def evaluate(version, events, window_minutes):
    """Niveau, intervenant, compte, heure et éléments de justification d'un changement."""
    commands = [e for e in events if e.kind == K.CONFIG_COMMAND]
    logins = [e for e in events if e.kind == K.LOGIN_SUCCESS]
    command_accounts = sorted({e.account_name for e in commands})
    login_accounts = sorted({e.account_name for e in logins})
    evidence = [f"Fenêtre de corrélation : {window_minutes} minutes avant la détection "
                f"({_fmt(version.committed_at)})."]

    decisive = commands + logins
    if len(set(command_accounts + login_accounts)) > 1:
        evidence.append("Plusieurs comptes candidats dans la fenêtre.")
        return L.TO_VERIFY, None, "", None, evidence, decisive
    if any(not e.account_name.strip() or (e.account_id and e.account.username != e.account_name)
           for e in decisive):
        evidence.append("Compte absent ou incohérent dans les journaux. Vérification nécessaire.")
        return L.TO_VERIFY, None, "", None, evidence, decisive
    if len(command_accounts) == 1:
        last = max(commands, key=lambda e: e.occurred_at)
        evidence.append(f"{len(commands)} commande(s) de configuration journalisée(s) par "
                        f"{command_accounts[0]} ({last.source.get_kind_display()}), dernière à {_fmt(last.occurred_at)}.")
        if last.is_demo:
            from integrations.demo.activity import _rng

            _, digest = _rng(version.commit.hash, version.config_file.path)
            if last.external_id == f"demo-{digest[:24]}-1":
                evidence.append("Événement fictif lié au commit et au fichier par le générateur.")
                return L.CONFIRMED, last, command_accounts[0], last.occurred_at, evidence, decisive
        evidence.append("Aucun lien direct avec cette modification. Heure réelle inconnue.")
        return L.CORRELATED, last, command_accounts[0], None, evidence, decisive
    if len(login_accounts) == 1:
        first = min(logins, key=lambda e: e.occurred_at)
        evidence.append(f"Seule session ouverte sur l'équipement : {login_accounts[0]} à {_fmt(first.occurred_at)} "
                        f"({first.source.get_kind_display()}). Aucune commande de configuration journalisée : "
                        "heure réelle de l'intervention inconnue.")
        return L.CORRELATED, first, login_accounts[0], None, evidence, logins
    return None


def correlate(versions=None, is_demo=False):
    """Recalcule les attributions automatiques. Renvoie des compteurs."""
    sources = LogSource.objects.filter(is_enabled=True, is_demo=is_demo)
    if not sources.exists():
        return {"statut": "aucune source de journalisation active", "creees": 0, "modifiees": 0}
    window = timedelta(minutes=PortalSetting.load().attribution_window_minutes)
    events = (DeviceAccessEvent.objects.filter(source__in=sources, device__isnull=False, is_demo=is_demo,
                                               kind__in=(K.CONFIG_COMMAND, K.LOGIN_SUCCESS))
              .select_related("source", "account__operator").order_by("occurred_at"))
    by_device = defaultdict(list)
    for event in events:
        by_device[event.device_id].append(event)
    if versions is None:
        versions = ConfigVersion.objects.filter(commit__is_reachable=True, device_id__in=list(by_device))
    versions = (versions.select_related("device", "commit", "config_file", "observation")
                .exclude(attribution__method=ChangeAttribution.Method.MANUAL))
    existing = {a.version_id: a for a in ChangeAttribution.objects.select_related("operator").filter(version__in=versions)}

    event_time = attrgetter("occurred_at")
    created = updated = 0
    with transaction.atomic():
        for version in versions.iterator(chunk_size=500):
            timeline = by_device.get(version.device_id, [])
            start = bisect_left(timeline, version.committed_at - window, key=event_time)
            end = bisect_right(timeline, version.committed_at, key=event_time)
            candidates = timeline[start:end]
            result = evaluate(version, candidates, int(window.total_seconds() // 60)) if candidates else None
            current = existing.get(version.pk)
            if result is None:
                continue
            level, event, account, intervention_at, evidence, related = result
            if current and current.level == L.CONFIRMED:
                continue
            observation = getattr(version, "observation", None)
            if observation and observation.state in ("first", "identified") and level != L.CONFIRMED:
                if not account or account.lower() != observation.original.lower():
                    level = L.CONFLICT
                    evidence.append(f"Désaccord avec l’en-tête de l’équipement ({observation.label}).")
                elif current and current.level == L.EQUIPMENT:
                    continue
            operator = event.account.operator if event is not None and event.account_id else None
            values = {"level": level, "method": ChangeAttribution.Method.AUTOMATIC, "operator": operator,
                      "account_name": account, "source_kind": event.source.kind if event else "",
                      "evidence": evidence, "intervention_at": intervention_at,
                      "is_demo": all(e.is_demo for e in related)}
            if current is None:
                current = ChangeAttribution.objects.create(version=version, **values)
                created += 1
            elif any(getattr(current, k) != v for k, v in values.items()):
                automatic = ChangeAttribution.objects.filter(pk=current.pk, method=ChangeAttribution.Method.AUTOMATIC).exclude(level=L.CONFIRMED)
                if not automatic.update(updated_at=timezone.now(), **values):
                    continue
                updated += 1
            else:
                continue
            current.events.set(related)
    return {"statut": "ok", "creees": created, "modifiees": updated}
