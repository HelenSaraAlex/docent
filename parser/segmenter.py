"""Stage 3: section -> semantic units. Owner: M1.

`segment_section` is still M1's to write. `heuristic_type` is implemented here
because M2's enricher imports it for the `ENRICH_ENABLED=false` path (cut-line #4)
and it is the insurance policy against a dead API key on demo day.
"""
from __future__ import annotations

import re

from backend.models.core import ContentType, Section, SemanticUnit

SOFT_MAX_TOKENS = 800       # split a giant section, but never mid-sentence, never mid-table


def segment_section(section: Section, document_id: str) -> list[SemanticUnit]:
    """Split a leaf section into semantic units on natural boundaries.

    A table is one unit; a warning callout is one unit; procedure list items may be
    their own units or grouped. Guardrail: SOFT_MAX_TOKENS, respected at sentence
    and table boundaries only.
    """
    raise NotImplementedError("M1: parser/segmenter.segment_section")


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
