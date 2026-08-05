"""Impact analysis (12_MEM_B.MD §P1) — owner: B. The query pipeline in reverse,
80% a re-shoot of `validation_service.py`.

DIRECTION (deliberately named to be unambiguous, same discipline as validation):
  base_document_id -- the doc we READ CHANGED units FROM (the new or updated document)
  target KB        -- the KNOWLEDGE BASE we retrieve evidence from and judge (the
                      existing body of design / product / policy knowledge that may now
                      be out of date, or may now be contradicted)

The target is a knowledge base, not a single document: a KB is a published knowledge
skill in the registry (`kb_service`), so "what does this change break?" is asked against
everything the organisation has compiled on that domain, and evidence can be retrieved
from any member document in one scoped vector query. A caller that still passes a single
`target_document_id` gets a one-document KB — same code path, no second pipeline.

Unlike `validate`, the question is not "is this compliant" but "what has to change": a
unit here is `contradicts`, `impacted`, `no_change`, or `unclear` — never
"violation"/"compliant".

  contradicts -- the KB already states something the change directly conflicts with; both
                 cannot be true at once, so one of them has to be rewritten. This is the
                 case the update/add flow exists to catch and it is ranked above
                 `impacted` everywhere.
  impacted    -- no direct conflict, but the KB must change (or is silent where the
                 change now requires something explicit).

`unclear` carries the guarantee contract §5.3 states, which is the OPPOSITE of
validation's: absence of evidence is not absence of impact, so a change with no relevant
KB excerpt is `unclear` — never `no_change`, and never `contradicts` (you cannot
contradict wording you never retrieved). Enforced in `_row`, not merely requested in the
prompt.

Rows are additionally rolled up into `modules`: the affected areas of the knowledge base,
named by the judge from the evidence it actually read. `modules` is the tabular answer —
one row per affected module with its required changes — and `rows` is the audit trail
underneath it.
"""
from __future__ import annotations

import logging
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from backend.models.core import ContentType, DocumentManifest, SemanticUnit, iter_units
from backend.services import kb_service, manifest_store
from backend.services.query_service import SNIPPET_CHARS, Timer
from embeddings.base import get_provider
from llm import claude_client
from vector_store.base import Hit, get_store

log = logging.getLogger(__name__)

FALLBACK_MAX_UNITS = 8      # cap for the untyped-document fallback in select_changes

CHANGE_TYPES = (ContentType.VALIDATION_RULE, ContentType.EXCEPTION,
                ContentType.SPECIFICATION, ContentType.DEFINITION)
MAX_WORKERS = 4
EVIDENCE_TOP_N = 6          # a KB spans several documents; one more slot than single-doc
NO_PRIOR_VERSION_NOTE = "no prior version available; treated all typed units as changes"

STATUS_ORDER = {"contradicts": 0, "impacted": 1, "unclear": 2, "no_change": 3}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
VALID_STATUS = set(STATUS_ORDER)
VALID_SEVERITY = set(SEVERITY_ORDER)
ACTIONABLE = ("contradicts", "impacted")

UNNAMED_MODULE = "Unattributed"
MODULE_NAME_CHARS = 60

JUDGE_SYSTEM = """You assess whether an existing knowledge base still holds after a new or \
updated document changed something, using ONLY the excerpts provided.

Decide:
- "contradicts" — an excerpt states something the changed unit directly conflicts with:
                  both cannot be true at the same time (a different threshold, deadline,
                  owner, rule or definition for the same thing). Requires an excerpt you
                  can point at.
- "impacted"    — no direct conflict, but an excerpt describes something that no longer
                  satisfies the changed unit, or is silent where the change now requires
                  something explicit.
- "no_change"   — an excerpt already satisfies it.
- "unclear"     — the excerpts do not address it. Use this rather than guessing; absence
                  of evidence is NOT absence of impact.

Also name the affected MODULE: the product / design / policy area the excerpts belong to,
as a person on the team would refer to it (e.g. "Beneficiary Data Capture", "Sanctions
Screening", "Audit Trail"). Derive it from the excerpt headings and content — 2-4 words,
Title Case, no document names, no section numbers. Use the SAME name for excerpts that
belong to the same area. Empty string only when there are no excerpts.

Return JSON: {"status": "...", "severity": "high"|"medium"|"low",
              "module": "<the affected module, 2-4 words, or empty string>",
              "required_change": "<the concrete change the knowledge base needs, \
imperative, <=2 sentences, or empty string when no_change>",
              "explanation": "<=2 sentences quoting the decisive wording from both sides>",
              "cited": [<excerpt numbers you relied on>]}
severity: high for any contradiction, and when the changed unit is mandatory \
("must"/"shall") and unmet; medium when partial or unclear on a mandatory unit; low \
otherwise."""


# --------------------------------------------------------------------------- #
# change selection
# --------------------------------------------------------------------------- #

def select_changes(manifest: DocumentManifest, max_units: int,
                    changed_unit_ids: list[str] | None = None,
                    ) -> tuple[list[SemanticUnit], list[str]]:
    """changed_unit_ids (from a source refresh) wins: that is a true delta, so it
    carries NO notes. Otherwise every typed unit, with a note that a full scan was
    substituted for a delta — never silently pretend a full scan IS a delta.

    A brand-new document added to a knowledge base has no delta by definition, so it
    lands on the full-scan path and the note says so."""
    units = iter_units(manifest)
    if changed_unit_ids:
        wanted = set(changed_unit_ids)
        picked = [u for u in units if u.id in wanted]
        notes: list[str] = []
        # §5.3: `notes` carries every degradation as a human-readable string. An
        # empty or partial match against a supplied delta is a degradation — a
        # silent all-zero report reads as "no impact" instead of "nothing matched".
        missing = len(wanted) - len(picked)
        if not picked:
            notes.append(
                f"none of the {len(wanted)} changed unit ids supplied exist in this "
                "document; nothing was assessed")
        elif missing > 0:
            notes.append(f"{missing} of the {len(wanted)} changed unit ids supplied "
                         "were not found in this document and were skipped")
        if len(picked) > max_units:
            notes.append(f"delta of {len(picked)} changed units truncated to the "
                         f"first {max_units}")
        return picked[:max_units], notes
    typed = [u for u in units if u.content_type in CHANGE_TYPES]
    notes = [NO_PRIOR_VERSION_NOTE]
    if not typed and units:
        # A document whose units are all narrative (Overview/Procedure/Example) would
        # otherwise produce a zero-row report indistinguishable from "nothing is
        # impacted". Assess everything and say why — a wide, declared scan beats a
        # silent empty one. Typical of short wiki pages, which is exactly what a
        # Confluence source produces.
        # Capped tighter than max_units on purpose: this path fires on short wiki
        # pages, where 20 judge calls would be a surprise bill and a slow demo.
        fallback_cap = min(max_units, FALLBACK_MAX_UNITS)
        typed = list(units)[:fallback_cap]
        notes.append(f"no {'/'.join(c.value for c in CHANGE_TYPES)} units in this "
                     f"document; assessed "
                     + (f"all {len(typed)} units instead" if len(units) <= fallback_cap
                        else f"the first {fallback_cap} of {len(units)} units instead"))
    if len(typed) > max_units:
        notes.append(f"{len(typed)} candidate units found; assessed the first {max_units}")
    return typed[:max_units], notes


# --------------------------------------------------------------------------- #
# judging one change
# --------------------------------------------------------------------------- #

def _meta(h: Hit, key: str) -> str:
    v = (h.metadata or {}).get(key, "")
    return "" if v is None else str(v)


def _evidence_block(i: int, h: Hit) -> str:
    # The document title is part of the block now: a KB spans several documents, and a
    # judge that cannot tell them apart writes explanations that cite the wrong one.
    return (f"[{i}] ({_meta(h, 'document_title') or _meta(h, 'document_id')} "
            f"| § {_meta(h, 'section_path')} | {_meta(h, 'heading')}) {h.content}")


def _judge_prompt(change: SemanticUnit, base_title: str, kb_name: str,
                   evidence: list[Hit]) -> str:
    blocks = "\n".join(_evidence_block(i, h) for i, h in enumerate(evidence, 1)) \
        or "(no excerpt in the knowledge base was relevant to this change)"
    return (f'CHANGED / NEW UNIT (from "{base_title}", § {change.section_path}):\n'
            f'{change.content}\n\n'
            f'EXISTING KNOWLEDGE BASE EXCERPTS ("{kb_name}"):\n{blocks}')


def _citation(h: Hit) -> dict:
    return {
        "unit_id": h.unit_id,
        "document_id": _meta(h, "document_id"),
        "document_title": _meta(h, "document_title"),
        "section_path": _meta(h, "section_path"),
        "heading": _meta(h, "heading"),
        "snippet": h.content[:SNIPPET_CHARS].strip(),
        "score": round(float(h.score), 4),
    }


def _clean_module(raw: Any) -> str:
    """Trim the judge's module name to something a table column can hold.

    Names are free text from a model, so they are normalised here and nowhere else —
    grouping happens on `_module_key`, which casefolds this result.
    """
    name = " ".join(str(raw or "").split())
    name = name.strip(" .:-–—\"'")
    if len(name) > MODULE_NAME_CHARS:
        name = name[:MODULE_NAME_CHARS].rstrip() + "…"
    return name


def _module_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def _fallback_module(evidence: list[Hit]) -> str:
    """When the judge names nothing, name the module after the best-scoring excerpt.

    Heading first, then the root of its section path, then the document title — always
    something a reviewer can navigate to, never a blank cell.
    """
    if not evidence:
        return UNNAMED_MODULE
    top = evidence[0]
    heading = _meta(top, "heading").strip()
    if heading:
        return _clean_module(heading)
    root = _meta(top, "section_path").split(">")[0].strip()
    title = _meta(top, "document_title").strip()
    return _clean_module(f"{title} {root}".strip()) or UNNAMED_MODULE


def _coerce(verdict: Any) -> tuple[str, str, str, str, str, list[int]]:
    if not isinstance(verdict, dict):
        raise ValueError(f"judge returned {type(verdict).__name__}, expected object")
    status = str(verdict.get("status", "")).strip().lower()
    if status not in VALID_STATUS:
        status = "unclear"                          # never guess a decided status
    severity = str(verdict.get("severity", "")).strip().lower()
    if severity not in VALID_SEVERITY:
        severity = "low" if status == "no_change" else "medium"
    required_change = str(verdict.get("required_change", "")).strip()
    module = _clean_module(verdict.get("module"))
    cited = [int(c) for c in (verdict.get("cited") or []) if str(c).strip().lstrip("-").isdigit()]
    explanation = str(verdict.get("explanation", "")).strip() or "no explanation returned"
    return status, severity, module, required_change, explanation, cited


def _row(change: SemanticUnit, evidence: list[Hit], status: str, severity: str,
          module: str, required_change: str, explanation: str, cited: list[int]) -> dict:
    picked = [h for i, h in enumerate(evidence, 1) if i in set(cited)] or evidence
    if status == "unclear" and not cited:
        picked = evidence                            # show what we looked at, even inconclusive

    # Contract §5.3, enforced here rather than only asked for in the prompt:
    # "No relevant target section => `unclear`, never `no_change` — absence of
    # evidence is not absence of impact." A model that answers `no_change` off an
    # empty excerpt list is asserting compliance it never saw, and one that answers
    # `contradicts` off an empty list is asserting a conflict with wording it never
    # read — the more dangerous of the two, since `contradicts` sorts to the top.
    if not evidence and status in ("no_change", "contradicts"):
        was, status, severity = status, "unclear", "medium"
        explanation = ("no excerpt was retrieved from the knowledge base, so this cannot "
                       f"be assessed (the judge answered {was}): " + explanation)
    if status == "no_change":
        severity = "low"                             # §5.3: `low` when `no_change`
    if status == "contradicts":
        severity = "high"                            # a live conflict is never low-priority
    if status != "no_change" and not module:
        module = _fallback_module(picked)
    return {
        "change_unit_id": change.id,
        "change_section_path": change.section_path,
        "change_text": change.content,
        "module": module or UNNAMED_MODULE,
        "status": status,
        "severity": severity,
        "required_change": required_change,
        "explanation": explanation,
        "evidence_citations": [_citation(h) for h in picked],
    }


def _where(document_ids: list[str]) -> dict | None:
    """Scope retrieval to the knowledge base — `$in` across its member documents.

    None means "no members", and the caller must NOT fall through to an unscoped query:
    that would retrieve the changed document's own words back and every row would look
    settled. `_assess` treats it as zero evidence instead.
    """
    if not document_ids:
        return None
    if len(document_ids) == 1:
        return {"document_id": {"$eq": document_ids[0]}}
    return {"document_id": {"$in": list(document_ids)}}


def _assess(change: SemanticUnit, change_vec: list[float], base_title: str,
            kb_name: str, document_ids: list[str]) -> tuple[dict, dict]:
    """One changed unit -> (row, usage). Never raises: one bad row must not void the report."""
    evidence: list[Hit] = []
    try:
        where = _where(document_ids)
        if where is not None:
            evidence = get_store().query(change_vec, top_n=EVIDENCE_TOP_N, where=where)
        text, usage = claude_client.complete(
            _judge_prompt(change, base_title, kb_name, evidence),
            system=JUDGE_SYSTEM, max_tokens=600, json_mode=True)
        status, severity, module, required_change, explanation, cited = _coerce(
            claude_client.extract_json(text))
        return (_row(change, evidence, status, severity, module, required_change,
                     explanation, cited), usage)
    except Exception as e:      # noqa: BLE001 — degrade this one row, keep the report
        log.warning("[impact] change %s failed: %s: %s", change.id, type(e).__name__, e)
        return (_row(change, evidence, "unclear", "medium", "", "",
                     f"assessment failed: {type(e).__name__}: {e}", []),
                {"prompt_tokens": 0, "completion_tokens": 0, "total": 0})


# --------------------------------------------------------------------------- #
# module roll-up — the tabular answer
# --------------------------------------------------------------------------- #

def _sort_key(row: dict) -> tuple[int, int, str]:
    return (STATUS_ORDER.get(row["status"], 9),
            SEVERITY_ORDER.get(row["severity"], 9),
            row.get("change_section_path", ""))


def build_modules(rows: list[dict]) -> list[dict]:
    """Roll assessed changes up into one entry per affected knowledge-base module.

    Only actionable rows (`contradicts` / `impacted`) and `unclear` ones make a module:
    a `no_change` row has, by definition, nothing to put in a "required changes" column,
    and listing it would pad the table with rows a reviewer must read to discover they
    are empty. A module's status and severity are the WORST of its rows, so a module
    with one contradiction never reads as merely impacted.

    Pure function of `rows` — no IO, so it is directly unit-testable.
    """
    groups: OrderedDict[str, dict] = OrderedDict()
    for row in rows:
        if row["status"] == "no_change":
            continue
        name = row.get("module") or UNNAMED_MODULE
        key = _module_key(name)
        g = groups.get(key)
        if g is None:
            g = groups[key] = {
                "module": name,
                "status": row["status"],
                "severity": row["severity"],
                "change_count": 0,
                "contradicts": 0,
                "impacted": 0,
                "unclear": 0,
                "documents": [],
                "sections": [],
                "required_changes": [],
                "change_unit_ids": [],
            }
        g["change_count"] += 1
        g[row["status"]] = g.get(row["status"], 0) + 1
        if STATUS_ORDER.get(row["status"], 9) < STATUS_ORDER.get(g["status"], 9):
            g["status"] = row["status"]
        if SEVERITY_ORDER.get(row["severity"], 9) < SEVERITY_ORDER.get(g["severity"], 9):
            g["severity"] = row["severity"]
        g["change_unit_ids"].append(row["change_unit_id"])
        if row.get("required_change"):
            _append_unique(g["required_changes"], row["required_change"])
        else:
            # An `unclear` row has no required change to state; naming the gap is the
            # honest cell content, and it is what a reviewer has to action.
            _append_unique(g["required_changes"],
                           f"Review manually — § {row['change_section_path']} could not be "
                           "assessed from the knowledge base's own wording.")
        for c in row.get("evidence_citations") or []:
            title = c.get("document_title") or c.get("document_id") or ""
            if title:
                _append_unique(g["documents"], title)
            if c.get("section_path"):
                _append_unique(g["sections"], c["section_path"])

    out = list(groups.values())
    out.sort(key=lambda g: (STATUS_ORDER.get(g["status"], 9),
                            SEVERITY_ORDER.get(g["severity"], 9),
                            -g["change_count"],
                            g["module"].casefold()))
    return out


def _append_unique(seq: list[str], value: str) -> None:
    if value not in seq:
        seq.append(value)


# --------------------------------------------------------------------------- #
# the report
# --------------------------------------------------------------------------- #

def analyze_impact(base_document_id: str, target_document_id: str | None = None,
                    max_units: int = 20, changed_unit_ids: list[str] | None = None,
                    target_kb: str | None = None) -> dict:
    """base_document_id -- the new or updated document we READ CHANGED units FROM
       target_kb        -- the knowledge base (a published knowledge skill domain) we
                           retrieve evidence from and judge
       target_document_id -- legacy single-document target; becomes a one-document KB

    Exactly one of `target_kb` / `target_document_id` is required; `target_kb` wins if
    both are supplied. The base document is always excluded from the KB — a document
    added to a knowledge base must not be judged against itself.

    Raises kb_service.KnowledgeBaseError when `target_kb` is not published.
    """
    t = Timer()
    max_units = max(1, min(int(max_units or 20), 20))

    base_m = manifest_store.read(base_document_id)

    if target_kb:
        kb = kb_service.resolve(target_kb, exclude_document_ids=[base_document_id])
    elif target_document_id:
        ids = [] if target_document_id == base_document_id else [target_document_id]
        kb = kb_service.ad_hoc(ids)
        if not ids:
            kb["notes"].append("the target document is the changed document itself; a "
                               "document is never judged against itself")
    else:
        raise ValueError("one of target_kb or target_document_id is required")

    changes, notes = select_changes(base_m, max_units, changed_unit_ids)
    notes = list(kb["notes"]) + notes

    log.info("[impact] base_document_id=%s (%d changes) kb=%s (%d docs)",
             base_document_id, len(changes), kb["name"], len(kb["document_ids"]))

    rows: list[dict] = []
    usages: list[dict] = []
    if changes:
        # One batched embed call, same reasoning as validate(): sentence-transformers
        # is far happier with one call than with four threads each calling it.
        vecs = get_provider().embed([c.content for c in changes])
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            for row, usage in pool.map(
                lambda pair: _assess(pair[0], pair[1], base_m.title,
                                     kb["name"], kb["document_ids"]),
                list(zip(changes, vecs)),
            ):
                rows.append(row)
                usages.append(usage)

    rows.sort(key=_sort_key)
    modules = build_modules(rows)
    summary = {"total": len(rows),
               "contradicts": sum(1 for r in rows if r["status"] == "contradicts"),
               "impacted": sum(1 for r in rows if r["status"] == "impacted"),
               "unclear": sum(1 for r in rows if r["status"] == "unclear"),
               "no_change": sum(1 for r in rows if r["status"] == "no_change"),
               "modules": len(modules)}

    return {
        "base_document_id": base_document_id,
        "base_title": base_m.title,
        # Kept so existing callers/fixtures keep rendering; with a real KB target these
        # describe the KB, not one document.
        "target_document_id": target_document_id or "",
        "target_title": kb["name"],
        "target_kb": {
            "domain": kb["domain"],
            "name": kb["name"],
            "description": kb.get("description", ""),
            "document_ids": kb["document_ids"],
            "documents": kb["documents"],
        },
        "summary": summary,
        "notes": notes,
        "modules": modules,
        "rows": rows,
        "token_usage": claude_client.merge_usage(*usages) if usages else
                       {"prompt_tokens": 0, "completion_tokens": 0, "total": 0},
        "timing_ms": {"total": t.result()["total"]},
    }
