"""Moteur de synchronisation NetBox / Oxidized / Git.

Garanties :
- exclusion mutuelle par verrou PostgreSQL (une seule exécution à la fois) ;
- chaque source est traitée dans sa propre transaction (Git : par lots),
  une source en échec n'empêche pas les autres et ne modifie rien ;
- le rapprochement et la consolidation s'exécutent toujours, sur les
  dernières données valides ;
- dry-run : tout est exécuté dans une transaction annulée à la fin,
  aucune écriture persistante (pas même l'exécution) ;
- rapport par étape : analysés, créés, modifiés, inchangés, anomalies,
  erreurs nettoyées.
"""

import logging
from dataclasses import dataclass, field

from django.conf import settings
from django.db import connection, transaction

from core.locks import LockNotAcquired, advisory_lock
from core.security import sanitize_error
from core.timeutils import utcnow
from integrations.models import Source, SourceState, SyncRun, SyncStep

from . import consolidation, git_import, matching, netbox, oxidized
from .common import AnomalyCollector, IntegrationError, SourceNotConfigured, open_anomaly_count
from .gitrepo import GitRepository

logger = logging.getLogger("integrations.sync")

SOURCES = (Source.NETBOX, Source.OXIDIZED, Source.GIT)
LOCK_NAME = "sync_network"


class SyncAlreadyRunning(Exception):
    pass


class SyncRefused(Exception):
    pass


@dataclass
class Connectors:
    """Accès aux sources. Une valeur None signifie « non configurée »."""

    netbox: object = None
    oxidized: object = None
    git: object = None
    is_demo: bool = False
    errors: dict = field(default_factory=dict)


def build_connectors():
    """Connecteurs réels à partir des paramètres (sources vides = désactivées)."""
    connectors = Connectors()
    try:
        connectors.netbox = netbox.NetBoxClient(
            settings.NETBOX_URL, settings.NETBOX_TOKEN, timeout=settings.NETBOX_TIMEOUT,
            verify=settings.NETBOX_VERIFY_SSL, page_size=settings.NETBOX_PAGE_SIZE,
        )
    except SourceNotConfigured as exc:
        connectors.errors[Source.NETBOX] = str(exc)
    try:
        connectors.oxidized = oxidized.OxidizedClient(
            settings.OXIDIZED_URL, timeout=settings.OXIDIZED_TIMEOUT,
            verify=settings.OXIDIZED_VERIFY_SSL,
        )
    except SourceNotConfigured as exc:
        connectors.errors[Source.OXIDIZED] = str(exc)
    try:
        connectors.git = GitRepository(
            settings.OXIDIZED_GIT_PATH, ref=settings.OXIDIZED_GIT_REF,
            timeout=settings.GIT_COMMAND_TIMEOUT,
        )
    except IntegrationError as exc:
        # Chemin absent : la source est configurée mais indisponible.
        if settings.OXIDIZED_GIT_PATH:
            connectors.git = _Unavailable(str(exc))
        else:
            connectors.errors[Source.GIT] = str(exc)
    return connectors


class _Unavailable:
    """Source configurée mais inutilisable : l'étape échouera proprement."""

    def __init__(self, message):
        self.message = message


@dataclass
class StepReport:
    source: str
    status: str
    analysed: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    anomalies: int = 0
    error: str = ""
    duration: float = 0.0
    details: dict = field(default_factory=dict)


@dataclass
class SyncReport:
    status: str
    dry_run: bool
    full: bool
    sources: list
    started_at: object = None
    finished_at: object = None
    run_id: int = None
    steps: list = field(default_factory=list)
    open_anomalies: int = 0
    is_demo: bool = False

    @property
    def duration(self):
        if self.started_at and self.finished_at:
            return (self.finished_at - self.started_at).total_seconds()
        return 0.0

    def totals(self):
        keys = ("analysed", "created", "updated", "unchanged", "anomalies")
        return {k: sum(getattr(s, k) for s in self.steps) for k in keys}


def _stage_function(source, connectors, full):
    if source == Source.NETBOX:
        return lambda anomalies, now: netbox.import_netbox(connectors.netbox, anomalies, now)
    if source == Source.OXIDIZED:
        return lambda anomalies, now: oxidized.import_oxidized(connectors.oxidized, anomalies, now)
    if source == Source.GIT:
        return lambda anomalies, now: git_import.import_git(connectors.git, anomalies, now, full=full)
    return _matching_stage


def _matching_stage(anomalies, now):
    from .common import StepStats

    stats = StepStats()
    matching.reconcile_devices(anomalies, now, stats)
    matching.reconcile_files(anomalies, stats)
    stats.details["fichiers_recalcules"] = consolidation.refresh_file_aggregates()
    devices = consolidation.consolidate_devices(now)
    stats.details["equipements"] = devices
    stats.details["versions_rattachees"] = consolidation.assign_versions_to_devices()
    stats.details["statistiques_quotidiennes"] = consolidation.rebuild_change_statistics()
    stats.updated += devices["updated"]
    stats.unchanged += devices["unchanged"]
    return stats


def _connector_for(source, connectors):
    return {
        Source.NETBOX: connectors.netbox,
        Source.OXIDIZED: connectors.oxidized,
        Source.GIT: connectors.git,
    }.get(source, True)


def _update_state(source, now, ok, error=""):
    state, _ = SourceState.objects.get_or_create(source=source)
    state.last_attempt_at = now
    state.last_status = "success" if ok else "failed"
    if ok:
        state.last_success_at = now
        state.last_error = ""
        state.consecutive_failures = 0
    else:
        state.last_error = error[:500]
        state.consecutive_failures += 1
    state.save()


def _run_step(run, source, connectors, full):
    started = utcnow()
    connector = _connector_for(source, connectors)
    report = StepReport(source=source, status=SyncStep.Status.SKIPPED)

    if connector is None:
        report.error = connectors.errors.get(source, "Source non configurée.")
    else:
        anomalies = AnomalyCollector(source, run)
        try:
            if isinstance(connector, _Unavailable):
                raise IntegrationError(connector.message)
            function = _stage_function(source, connectors, full)
            if source == Source.GIT:
                stats = function(anomalies, started)
                with transaction.atomic():
                    anomalies.persist()
            else:
                with transaction.atomic():
                    stats = function(anomalies, started)
                    anomalies.persist()
            report.status = SyncStep.Status.SUCCESS
            report.analysed, report.created = stats.analysed, stats.created
            report.updated, report.unchanged = stats.updated, stats.unchanged
            report.details = stats.details
            report.anomalies = len(anomalies)
            _update_state(source, started, ok=stats.details.get("reponse_complete", True),
                          error="Collecte incomplète.")
        except Exception as exc:  # une source ne doit jamais bloquer les autres
            if isinstance(exc, IntegrationError):
                message = sanitize_error(exc)
            else:
                message = sanitize_error(f"Erreur interne ({exc.__class__.__name__}) : {exc}")
            logger.warning("Étape %s en échec : %s", source, message)
            report.status = SyncStep.Status.FAILED
            report.error = message
            failure = AnomalyCollector(source, run)
            failure.add(
                "source_unavailable", "source",
                f"{Source(source).label} : {message} Dernières données valides conservées.",
                severity="error",
            )
            with transaction.atomic():
                failure.persist(resolve_missing=False)
            report.anomalies = 1
            _update_state(source, started, ok=False, error=message)

    report.duration = round((utcnow() - started).total_seconds(), 3)
    if run is not None:
        SyncStep.objects.create(
            run=run, source=source, status=report.status, started_at=started,
            finished_at=utcnow(), analysed=report.analysed, created=report.created,
            updated=report.updated, unchanged=report.unchanged, anomalies=report.anomalies,
            error_message=report.error[:500], details=report.details,
        )
    return report


def _execute(sources, connectors, full, trigger, dry_run):
    now = utcnow()
    # Une exécution « en cours » restante provient d'un arrêt brutal :
    # le verrou est détenu, elle ne peut plus être active.
    SyncRun.objects.filter(status=SyncRun.Status.RUNNING).update(
        status=SyncRun.Status.INTERRUPTED, finished_at=now,
    )
    run = SyncRun.objects.create(
        started_at=now, sources=",".join(sources), full=full, trigger=trigger,
        is_demo=connectors.is_demo,
    )
    report = SyncReport(
        status=SyncRun.Status.RUNNING, dry_run=dry_run, full=full, sources=list(sources),
        started_at=now, run_id=None if dry_run else run.pk, is_demo=connectors.is_demo,
    )
    for source in (*sources, Source.MATCHING):
        report.steps.append(_run_step(run, source, connectors, full))

    executed = [s for s in report.steps if s.status != SyncStep.Status.SKIPPED]
    failed = [s for s in executed if s.status == SyncStep.Status.FAILED]
    source_steps = [s for s in executed if s.source != Source.MATCHING]
    if not failed:
        report.status = SyncRun.Status.SUCCESS
    elif source_steps and len([s for s in source_steps if s in failed]) == len(source_steps):
        report.status = SyncRun.Status.FAILED
    else:
        report.status = SyncRun.Status.PARTIAL

    report.finished_at = utcnow()
    report.open_anomalies = open_anomaly_count()
    totals = report.totals()
    run.status = report.status
    run.finished_at = report.finished_at
    run.analysed, run.created = totals["analysed"], totals["created"]
    run.updated, run.unchanged = totals["updated"], totals["unchanged"]
    run.anomalies = report.open_anomalies
    run.error_message = "\n".join(f"{s.source} : {s.error}" for s in failed)
    run.save()
    return report


def check_data_origin(connectors):
    """Refuse de mélanger données réelles et données de démonstration."""
    conflicting = SyncRun.objects.filter(is_demo=not connectors.is_demo).exists()
    if conflicting:
        if connectors.is_demo:
            raise SyncRefused(
                "La base contient des données issues de sources réelles : "
                "le mode démonstration est refusé."
            )
        raise SyncRefused(
            "La base contient des données de démonstration : réinitialisez la base "
            "locale avant de synchroniser des sources réelles."
        )


def run_sync(connectors, sources=None, full=False, dry_run=False, trigger=SyncRun.Trigger.MANUAL):
    """Exécute la synchronisation. Lève SyncAlreadyRunning si une autre tourne."""
    sources = [s for s in SOURCES if not sources or s in sources]
    try:
        with advisory_lock(LOCK_NAME):
            check_data_origin(connectors)
            if dry_run:
                with transaction.atomic():
                    report = _execute(sources, connectors, full, trigger, dry_run=True)
                    transaction.set_rollback(True)
                return report
            report = _execute(sources, connectors, full, trigger, dry_run=False)
            if (not connectors.is_demo and not settings.DEMO_MODE and settings.OXIDIZED_GIT_PATH
                    and {Source.GIT, Source.MATCHING} <= {step.source for step in report.steps
                                                        if step.status == SyncStep.Status.SUCCESS}):
                from audit.discovery import analyse
                try:
                    result = analyse(incremental=True)
                    if result["errors"]:
                        logger.warning("Versions non analysées : %d", result["errors"])
                except Exception:
                    logger.warning("Analyse des en-têtes interrompue, reprise au prochain passage.")
                try:
                    from capacities.engine import run as capacities_run
                    from configurations.reader import LocalReader
                    reader = LocalReader(settings.OXIDIZED_GIT_PATH)
                    result = capacities_run(seconds=20, reader=lambda v: reader.read(v.commit.hash, v.config_file.path))
                    if any(k.startswith("erreurs") for k in result):
                        logger.warning("Analyse partielle des capacités.")
                except Exception:
                    logger.warning("Analyse des capacités reportée.")
            if report.totals()["created"]:
                refresh_statistics()
            return report
    except LockNotAcquired:
        raise SyncAlreadyRunning(
            "Une synchronisation est déjà en cours : exécution ignorée."
        ) from None


# Tables dont les statistiques du planificateur sont rafraîchies après un
# import : sans elles (tables jamais analysées ou analysées vides), les
# agrégations du tableau de bord peuvent choisir des plans très coûteux
# jusqu'au passage de l'autovacuum.
ANALYZED_TABLES = ("devices_region", "devices_site", "devices_device", "integrations_oxidizednode",
                   "integrations_sourcematch", "configurations_gitcommit", "configurations_configfile",
                   "configurations_configversion")


def refresh_statistics():
    """ANALYZE des tables principales du portail (base du portail uniquement)."""
    if connection.vendor != "postgresql":
        return False
    try:
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE " + ", ".join(ANALYZED_TABLES))
        return True
    except Exception as exc:  # statistiques : jamais bloquant
        logger.warning("Rafraîchissement des statistiques impossible (%s).", exc.__class__.__name__)
        return False


STATUS_LABELS = dict(SyncRun.Status.choices)
STEP_LABELS = dict(SyncStep.Status.choices)


def format_report(report):
    """Rapport texte en français (sans secret)."""
    lines = []
    title = "Simulation (dry-run) : aucune écriture" if report.dry_run else f"Exécution #{report.run_id}"
    if report.is_demo:
        title += " [démonstration]"
    lines.append(f"{title} — statut : {STATUS_LABELS.get(report.status, report.status)}")
    lines.append(
        f"Début : {report.started_at:%Y-%m-%d %H:%M:%S} UTC — durée : {report.duration:.2f} s"
        + (" — mode complet" if report.full else "")
    )
    lines.append(f"{'Étape':<14}{'Statut':<14}{'Analysés':>9}{'Créés':>8}{'Modifiés':>10}"
                 f"{'Inchangés':>11}{'Anomalies':>11}")
    for step in report.steps:
        lines.append(
            f"{Source(step.source).label:<14}{STEP_LABELS.get(step.status, step.status):<14}"
            f"{step.analysed:>9}{step.created:>8}{step.updated:>10}{step.unchanged:>11}{step.anomalies:>11}"
        )
        if step.error:
            lines.append(f"    -> {step.error}")
    lines.append(f"Anomalies ouvertes : {report.open_anomalies}")
    return "\n".join(lines)
