"""Comparaison de deux versions masquées d'une configuration.

Le calcul est effectué côté serveur sur le contenu DÉJÀ MASQUÉ ; le
navigateur ne reçoit que des lignes masquées, échappées, accompagnées de
leurs numéros. Chaque ligne affichée porte :
- kind : equal, delete, insert ou replace (ligne modifiée) ;
- ctx : vrai si la ligne inchangée est proche d'une différence ;
- block : index du bloc de différences (navigation).
"""

from dataclasses import dataclass, field
from difflib import SequenceMatcher
from html import escape

from django.utils.safestring import mark_safe

from .masking import MASK
from .summary import summarize

CONTEXT = 3
AUTOJUNK_THRESHOLD = 20_000


@dataclass
class DiffRow:
    kind: str
    old_no: int = None
    new_no: int = None
    old_html: str = ""
    new_html: str = ""
    ctx: bool = True
    block: int = None
    first_of_block: bool = False
    gap_start: bool = False


@dataclass
class DiffResult:
    rows: list = field(default_factory=list)
    added: int = 0
    removed: int = 0
    blocks: int = 0
    summary: list = field(default_factory=list)
    identical: bool = False


def _cell(text):
    html = escape(text, quote=False)
    if MASK in html:
        html = html.replace(MASK, f'<span class="secret-mask">{MASK}</span>')
    return mark_safe(html)


def _intraline(old, new):
    """Mise en évidence des portions modifiées entre deux lignes."""
    matcher = SequenceMatcher(None, old, new, autojunk=False)
    if matcher.ratio() < 0.5:
        return _cell(old), _cell(new)
    old_parts, new_parts = [], []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        a, b = old[i1:i2], new[j1:j2]
        if tag == "equal":
            old_parts.append(_cell(a))
            new_parts.append(_cell(b))
            continue
        if a:
            old_parts.append(f"<del>{_cell(a)}</del>")
        if b:
            new_parts.append(f"<ins>{_cell(b)}</ins>")
    return mark_safe("".join(old_parts)), mark_safe("".join(new_parts))


def compute_diff(old_lines, new_lines, context=CONTEXT):
    old_lines = list(old_lines or [])
    new_lines = list(new_lines or [])
    large = max(len(old_lines), len(new_lines)) > AUTOJUNK_THRESHOLD
    matcher = SequenceMatcher(None, old_lines, new_lines, autojunk=large)
    result = DiffResult(summary=summarize(old_lines, new_lines, matcher.get_opcodes()))
    block = -1

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                result.rows.append(DiffRow("equal", i1 + offset + 1, j1 + offset + 1,
                                           _cell(old_lines[i1 + offset]), _cell(new_lines[j1 + offset])))
            continue
        block += 1
        first = True
        old_chunk, new_chunk = old_lines[i1:i2], new_lines[j1:j2]
        result.removed += len(old_chunk)
        result.added += len(new_chunk)
        paired = min(len(old_chunk), len(new_chunk)) if tag == "replace" else 0
        for k in range(paired):
            old_html, new_html = _intraline(old_chunk[k], new_chunk[k])
            result.rows.append(DiffRow("replace", i1 + k + 1, j1 + k + 1, old_html, new_html,
                                       block=block, first_of_block=first))
            first = False
        for k in range(paired, len(old_chunk)):
            result.rows.append(DiffRow("delete", i1 + k + 1, None, _cell(old_chunk[k]), "",
                                       block=block, first_of_block=first))
            first = False
        for k in range(paired, len(new_chunk)):
            result.rows.append(DiffRow("insert", None, j1 + k + 1, "", _cell(new_chunk[k]),
                                       block=block, first_of_block=first))
            first = False

    result.blocks = block + 1
    result.identical = result.blocks == 0
    # Contexte : lignes inchangées à moins de `context` lignes d'une différence.
    changed = [i for i, row in enumerate(result.rows) if row.kind != "equal"]
    if changed:
        near = set()
        for i in changed:
            near.update(range(max(0, i - context), min(len(result.rows), i + context + 1)))
        for i, row in enumerate(result.rows):
            if row.kind == "equal":
                row.ctx = i in near
    mark_gaps(result.rows)
    return result


def mark_gaps(rows):
    """Première ligne de chaque série de lignes inchangées éloignées (repliables)."""
    previous_far = False
    for row in rows:
        far = row.kind == "equal" and not row.ctx
        row.gap_start = far and not previous_far
        previous_far = far
    return rows


def unified_rows(result):
    """Lignes du mode unifié : une ligne modifiée devient suppression + ajout."""
    rows = []
    for row in result.rows:
        if row.kind == "replace":
            rows.append(DiffRow("delete", row.old_no, None, row.old_html, "", ctx=True,
                                block=row.block, first_of_block=row.first_of_block))
            rows.append(DiffRow("insert", None, row.new_no, "", row.new_html, ctx=True, block=row.block))
        else:
            rows.append(row)
    # Dans le mode unifié, les suppressions d'un bloc précèdent ses ajouts.
    ordered, pending_ins = [], []
    for row in rows:
        if row.kind == "insert" and row.old_no is None and row.block is not None:
            pending_ins.append(row)
            continue
        if pending_ins and (row.kind == "equal" or row.first_of_block):
            ordered.extend(pending_ins)
            pending_ins = []
        ordered.append(row)
    ordered.extend(pending_ins)
    return mark_gaps(ordered)
