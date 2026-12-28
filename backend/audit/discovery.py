"""Lecture locale dans le processus de synchronisation, sous son verrou."""
from collections import Counter
from dataclasses import asdict, dataclass, field

from django.conf import settings
from django.db import transaction

from configurations.gitreader import GitBlobReader, ReaderError
from configurations.masking import MAX_BYTES
from configurations.models import ConfigVersion
from .headers import PARSERS, SHARED
from .models import HEADER_SOURCES, ChangeAttribution as Attribution, CommitObservation, NetworkAccount, Operator

Level = Attribution.Level


def classify(version, header, read):
    if not header:
        return "absent"
    previous = version.previous_version
    if header.at.year < 1970 or header.at > version.committed_at:
        return "clock"
    if previous:
        same = (previous.config_file_id == version.config_file_id or
                version.previous_path == previous.config_file.path)
        if not same or previous.device_id != version.device_id or previous.change_type == "deleted":
            return "history"
        try:
            old = read(previous)
        except ValueError:
            return "invalid_previous"
        if old == header:
            return "unchanged"
        if header.at <= previous.committed_at or (old and header.at <= old.at):
            return "clock"
    elif version.previous_commit_hash:
        return "history"
    if SHARED.match(header.username):
        return "shared"
    return "identified" if previous else "first"


@dataclass
class Report:
    counts: Counter = field(default_factory=Counter)
    seen: set = field(default_factory=set)
    new: set = field(default_factory=set)


def decide(version, source, header, state, report, dry):
    counts = report.counts
    decisions = Attribution.objects.filter(version=version)
    current = (decisions if dry else decisions.select_for_update()).first()
    if current:
        counts["existing"] += 1
    if not dry:
        values = dict(source=source, state=state, **(asdict(header) if header else {}))
        observation, created = CommitObservation.objects.get_or_create(version=version, defaults=values)
        # Un en-tête auparavant illisible peut le devenir : compléter l'observation.
        if not created and header and observation.state in ("absent", "invalid", "invalid_previous"):
            CommitObservation.objects.filter(pk=observation.pk).update(**values)
    if not header or state == "unchanged":
        return
    reliable = state in ("identified", "first")
    name = header.username
    accounts = list(NetworkAccount.objects.filter(username__iexact=name)[:2])
    account = accounts[0] if accounts else None
    if len(accounts) > 1 or (account and (account.is_demo or not account.operator_id)):
        reliable = False
    if reliable:
        report.seen.add(name)
    if current:
        if reliable and current.account_name and current.account_name.lower() != name:
            counts["conflicts"] += 1
            if not dry and current.method == Attribution.Method.AUTOMATIC and current.level == Level.CORRELATED:
                current.level = Level.CONFLICT
                current.save(update_fields=["level", "updated_at"])
        return
    counts["added"] += 1
    if reliable and not account:
        report.new.add(name)
    if dry:
        return
    level = Level.EQUIPMENT if reliable else Level.TO_VERIFY
    if reliable and not account:
        label = name.split("@")[0].replace(".", " ").replace("_", " ").replace("-", " ").title()
        op = Operator.objects.create(display_name=label, suggested=True)
        account = NetworkAccount.objects.create(username=name, operator=op)
    Attribution.objects.create(version=version, level=level, source_kind=source, account_name=name,
                               operator_id=account.operator_id if reliable else None,
                               evidence=[f"{HEADER_SOURCES[source]} uniquement. Plusieurs interventions possibles entre collectes."])


def analyse(device=None, dry=False, incremental=False):
    reader = GitBlobReader(settings.OXIDIZED_GIT_PATH, settings.GIT_COMMAND_TIMEOUT)
    versions = ConfigVersion.objects.filter(commit__is_reachable=True, device__isnull=False,
                                            is_binary=False).exclude(change_type="deleted")
    if device:
        versions = versions.filter(device__name=device)
    if incremental:
        versions = versions.filter(observation__isnull=True)
    versions = versions.select_related("device__device_type__manufacturer", "commit", "config_file",
                                       "previous_version__config_file", "previous_version__commit")
    report = Report()
    counts = report.counts
    for version in versions.order_by("pk").iterator(chunk_size=100):
        for source, (accept, parse) in PARSERS.items():
            if not accept(version.device):
                continue
            counts["versions"] += 1

            def read(v):
                return parse(reader.read(v.commit.hash, v.config_file.path, MAX_BYTES))

            try:
                header = read(version)
                state = classify(version, header, read)
            except ReaderError:
                counts["errors"] += 1
                break
            except ValueError:
                header, state = None, "invalid"
            counts[state] += 1
            if state in ("invalid", "invalid_previous"):
                counts["errors"] += 1
            with transaction.atomic():
                if not dry:
                    ConfigVersion.objects.select_for_update().get(pk=version.pk)
                decide(version, source, header, state, report, dry)
            break
    counts["identified"] = len(report.seen)
    counts["new"] = len(report.new)
    return counts
