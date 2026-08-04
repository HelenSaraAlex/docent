"""Stage 3: section -> semantic units. Owner: M1.

Two things live here. `segment_tree`/`segment_section` cut a section's blocks into the
atoms the whole system embeds, retrieves and cites. `heuristic_type` is the regex-only
classifier M2's enricher imports for the `ENRICH_ENABLED=false` path (cut-line #4) — the
insurance policy against a dead API key on demo day.

Unit ids are structural (`unit_id(document_id, section_path, ordinal)`), so the same slot
keeps its id across re-ingests and a document update is a diff, not a rebuild (§17).
`content` is VERBATIM: it is the text that gets cited, and nothing downstream may rewrite
it — derived text belongs in `summary`.
"""
from __future__ import annotations

import logging
import re

from backend.models.core import Block, ContentType, Section, SemanticUnit
from backend.models.ids import content_hash as make_content_hash
from backend.models.ids import unit_id as make_unit_id

log = logging.getLogger(__name__)

SOFT_MAX_TOKENS = 800       # split a giant section, but never mid-sentence, never mid-table
MIN_TAIL_TOKENS = 40        # a fragment this small merges backwards instead of standing alone

# Split only at a sentence end followed by a capital: the one place a cut cannot corrupt
# the meaning of a rule.
SENTENCE_BOUNDARY = re.compile(r"(?<=[.;:])\s+(?=[A-Z])")

# Structural kinds that are always their own unit, in precedence order for block_kind.
ATOMIC_KINDS = ("table", "callout", "code")
KIND_PRECEDENCE = ("table", "callout", "code", "list_item", "heading", "paragraph")

_ENCODER: object | None = None


def count_tokens(text: str) -> int:
    """tiktoken cl100k_base, with a len//4 fallback so a missing model never blocks parsing."""
    global _ENCODER
    if _ENCODER is None:
        try:
            import tiktoken
            _ENCODER = tiktoken.get_encoding("cl100k_base")
        except Exception as e:      # noqa: BLE001 — token counts are advisory, not correctness
            log.warning("[parser] tiktoken unavailable (%s); estimating tokens as len//4", e)
            _ENCODER = False
    if _ENCODER:
        try:
            return len(_ENCODER.encode(text))       # type: ignore[attr-defined]
        except Exception:                           # noqa: BLE001
            pass
    return max(1, len(text) // 4)


def segment_tree(sections: list[Section], block_map: dict[str, list[Block]],
                 document_id: str) -> int:
    """Fill `section.units` for every section in the tree, in place. Returns unit count.

    `order_index` is monotonic across the whole document (reading order), which is what
    `iter_units()` sorts on and what the skill generator relies on to keep clauses in
    order.
    """
    order = 0
    total = 0
    for section in _walk(sections):
        units = segment_section(section, block_map.get(section.id, []), document_id,
                               order_start=order)
        section.units = units
        order += len(units)
        total += len(units)
    if total == 0:
        log.warning("[parser] document_id=%s produced 0 units", document_id)
    return total


def segment_section(section: Section, blocks: list[Block], document_id: str,
                    order_start: int = 0) -> list[SemanticUnit]:
    """Split one section's blocks into semantic units on natural boundaries.

    A table is one unit; a callout is one unit; a code block is one unit; consecutive
    list items group together; paragraphs accumulate up to SOFT_MAX_TOKENS. A single
    oversized paragraph is split at sentence boundaries only.
    """
    chunks = _merge_tails(_chunk(blocks))
    units: list[SemanticUnit] = []
    for ordinal, (kind, text, members) in enumerate(chunks):
        text = text.strip()
        if not text:
            continue
        units.append(SemanticUnit(
            id=make_unit_id(document_id, section.path, ordinal),
            document_id=document_id,
            section_id=section.id,
            section_path=section.path,
            heading=section.heading,
            content=text,
            block_kind=kind,                      # type: ignore[arg-type]
            content_type=ContentType.OVERVIEW,    # M2's enricher sets the real one
            order_index=order_start + len(units),
            token_count=count_tokens(text),
            content_hash=make_content_hash(text),
            page=next((b.page for b in members if b.page is not None), None),
        ))
    return units


# --------------------------------------------------------------------------- #
# chunking
# --------------------------------------------------------------------------- #
Chunk = tuple[str, str, list[Block]]        # (block_kind, text, contributing blocks)


def _chunk(blocks: list[Block]) -> list[Chunk]:
    out: list[Chunk] = []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        if b.kind in ATOMIC_KINDS:
            out.append((b.kind, b.text, [b]))       # rule 1-3: never split, never merge
            i += 1
        elif b.kind == "list_item":
            run, i = _run(blocks, i, "list_item")
            out.extend(_group_items(run))           # rule 4: split at item boundaries only
        else:
            run, i = _run(blocks, i, None)
            out.extend(_group_paragraphs(run))      # rules 5-6
    return out


def _run(blocks: list[Block], i: int, kind: str | None) -> tuple[list[Block], int]:
    """Consume the maximal run of blocks of `kind` (or of non-atomic prose if None)."""
    run: list[Block] = []
    while i < len(blocks):
        b = blocks[i]
        matches = (b.kind == kind) if kind else (b.kind not in ATOMIC_KINDS
                                                and b.kind != "list_item")
        if not matches:
            break
        run.append(b)
        i += 1
    return run, i


def _group_items(run: list[Block]) -> list[Chunk]:
    """Group consecutive list items while under the cap; split at item boundaries only."""
    groups: list[Chunk] = []
    buf: list[Block] = []
    size = 0
    for b in run:
        t = count_tokens(b.text)
        if buf and size + t > SOFT_MAX_TOKENS:
            groups.append(("list_item", "\n".join(x.text for x in buf), buf))
            buf, size = [], 0
        buf.append(b)
        size += t
    if buf:
        groups.append(("list_item", "\n".join(x.text for x in buf), buf))
    return groups


def _group_paragraphs(run: list[Block]) -> list[Chunk]:
    groups: list[Chunk] = []
    buf: list[Block] = []
    size = 0

    def flush() -> None:
        nonlocal buf, size
        if buf:
            groups.append((_dominant(buf), "\n\n".join(b.text for b in buf), buf))
            buf, size = [], 0

    for b in run:
        t = count_tokens(b.text)
        if t > SOFT_MAX_TOKENS:
            flush()
            groups.extend(_split_sentences(b))       # rule 6: sentence boundaries only
            continue
        if buf and size + t > SOFT_MAX_TOKENS:
            flush()
        buf.append(b)
        size += t
    flush()
    return groups


def _split_sentences(b: Block) -> list[Chunk]:
    """One oversized paragraph -> several units, cut at the last sentence end before the cap."""
    sentences = SENTENCE_BOUNDARY.split(b.text)
    if len(sentences) == 1:
        # No sentence boundary anywhere (a giant unpunctuated table-of-contents line, say).
        # Splitting would corrupt it, so it stays one oversized unit — deliberately.
        log.info("[parser] oversized unpunctuated block kept whole (%d tokens)",
                 count_tokens(b.text))
        return [(b.kind, b.text, [b])]
    out: list[Chunk] = []
    buf: list[str] = []
    size = 0
    for s in sentences:
        t = count_tokens(s)
        if buf and size + t > SOFT_MAX_TOKENS:
            out.append((b.kind, " ".join(buf), [b]))
            buf, size = [], 0
        buf.append(s)
        size += t
    if buf:
        out.append((b.kind, " ".join(buf), [b]))
    return out


def _merge_tails(chunks: list[Chunk]) -> list[Chunk]:
    """Rule 7: a <40-token prose fragment merges backwards rather than standing alone.

    Atomic kinds (table/callout/code) never absorb and are never absorbed — a one-line
    warning callout is a legitimate unit and merging it would destroy the citation.
    """
    out: list[Chunk] = []
    for kind, text, members in chunks:
        if (out and kind not in ATOMIC_KINDS and out[-1][0] not in ATOMIC_KINDS
                and count_tokens(text) < MIN_TAIL_TOKENS):
            pk, ptext, pmembers = out[-1]
            joiner = "\n" if kind == "list_item" == pk else "\n\n"
            out[-1] = (_dominant_kinds([pk, kind]), f"{ptext}{joiner}{text}", pmembers + members)
            continue
        out.append((kind, text, members))
    return out


def _dominant(blocks: list[Block]) -> str:
    return _dominant_kinds([b.kind for b in blocks])


def _dominant_kinds(kinds: list[str]) -> str:
    for k in KIND_PRECEDENCE:
        if k in kinds:
            return "paragraph" if k == "heading" else k
    return "paragraph"


def _walk(sections: list[Section]) -> list[Section]:
    out: list[Section] = []

    def rec(s: Section) -> None:
        out.append(s)
        for c in s.children:
            rec(c)

    for s in sections:
        rec(s)
    return out


# --------------------------------------------------------------------------- #
# heuristic_type — FROZEN import path (contract §6):
#     from parser.segmenter import heuristic_type
# --------------------------------------------------------------------------- #

# Ordered most-specific first. Explicit prose markers beat modal verbs, so
# "Warning: you must not ..." classifies as Warning rather than ValidationRule.
_MARKER_WARNING = re.compile(
    r"^\s*(?:\**)?(warning|caution|important|note|attention|nb)\b\s*[:.\-—]", re.I)
_MARKER_EXAMPLE = re.compile(
    r"^\s*(?:\**)?(example|examples|sample|for example|e\.g\.|illustration)\b\s*[:.\-—]?", re.I)
_MARKER_FAQ = re.compile(r"^\s*(?:q\s*[:.\)]|question\s*[:.]|faq\b)", re.I)

_EXCEPTION = re.compile(
    r"\b(?:does not apply|shall not apply|is exempt|are exempt|exemption|except (?:where|when|for|as)|"
    r"unless (?:otherwise )?(?:specified|stated|agreed|required)|waived|derogation|"
    r"notwithstanding)\b", re.I)

_VALIDATION = re.compile(
    r"\b(?:must(?:\s+not)?|shall(?:\s+not)?|is required to|are required to|is mandatory|are mandatory|"
    r"may not|shall be rejected|will be rejected|is prohibited|are prohibited|"
    r"minimum of|maximum of|no later than|at least)\b", re.I)

# "means" must be the VERB, not the noun. A bare \bmeans\b also fires on
# "by authenticated means" / "by electronic means", which is how a numbered repair
# procedure ends up classified as a Definition. Requiring a following determiner
# keeps "X means the party that ..." and drops the noun sense.
_DEFINITION = re.compile(
    r"\b(?:means\s+(?:a|an|the|any|either|each)\b|is defined as|are defined as|"
    r"refers to|denotes|shall mean|"
    r"for the purposes of this (?:document|policy|section))\b", re.I)

_PROCEDURE = re.compile(
    r"(?:^\s*(?:step\s*\d+|\d+[.)]\s)|\bfollow(?:ing)? (?:these )?steps\b|"
    r"\bfirst,\b.*\bthen\b|\bproceed to\b|\bin order to .*, (?:do|complete|submit)\b)", re.I | re.S)

# Enumerated steps rarely start at character zero — real docs write
# "To process an inbound message: 1. Validate ... 2. Apply ...". Two or more
# numbered items anywhere is a structural signal that beats any keyword.
_STEP_ITEM = re.compile(r"(?:^|[\s:;])\d+[.)]\s+\S")
MIN_STEPS = 2

# No trailing \b here: alternatives ending in a digit or punctuation ("field 32A",
# "format:", "numeric(") have no word boundary after them, and a trailing \b would
# silently reject every one of them.
_SPECIFICATION = re.compile(
    r"\b(?:field\s*\d|tag\s*\d|format\s*[:=]|length\s*[:=]|max(?:imum)? length\b|"
    r"character set\b|alphanumeric\b|numeric\(|data type\b|syntax\b|message structure\b|"
    r"schema\b|column\b|parameter\b)", re.I)

_WARNING_BODY = re.compile(
    r"\b(?:will (?:be )?(?:fail|reject|result in (?:a )?(?:penalty|fine|breach))|"
    r"common (?:error|mistake)|beware|risk of|do not\b)", re.I)

_QUESTION = re.compile(r"\?\s")


def heuristic_type(text: str, block_kind: str = "paragraph") -> ContentType:
    """Regex-only classifier — the ENRICH_ENABLED=false fallback (cut-line #4).

    Deliberately conservative: when nothing matches confidently it returns
    OVERVIEW rather than guessing, because a wrong `content_type` is worse than an
    untyped one (M3 filters on it and would silently drop the unit).
    """
    t = (text or "").strip()
    if not t:
        return ContentType.OVERVIEW

    # Structural signals from the parser beat any prose heuristic.
    if block_kind == "table":
        return ContentType.SPECIFICATION
    if block_kind == "code":
        return ContentType.EXAMPLE

    head = t[:200]

    if _MARKER_WARNING.search(head):
        return ContentType.WARNING
    if _MARKER_EXAMPLE.search(head):
        return ContentType.EXAMPLE
    if _MARKER_FAQ.search(head) or (_QUESTION.search(t) and len(t.split()) > 12):
        return ContentType.FAQ
    if _EXCEPTION.search(t):
        return ContentType.EXCEPTION
    # A definition marker in the opening clause outranks a modal verb later on:
    # "Beneficiary means the party that must be credited" is a Definition.
    if _DEFINITION.search(head):
        return ContentType.DEFINITION
    # An enumerated list of >=2 steps is structural, so it outranks the modal verbs
    # below: a procedure whose steps say "must" is still a procedure. Flip this
    # below _VALIDATION if your corpus writes rule lists as numbered items.
    if len(_STEP_ITEM.findall(t)) >= MIN_STEPS:
        return ContentType.PROCEDURE
    if _VALIDATION.search(t):
        return ContentType.VALIDATION_RULE
    if _WARNING_BODY.search(t):
        return ContentType.WARNING
    if _PROCEDURE.search(t):
        return ContentType.PROCEDURE
    if _DEFINITION.search(t):
        return ContentType.DEFINITION
    if _SPECIFICATION.search(t):
        return ContentType.SPECIFICATION
    return ContentType.OVERVIEW
