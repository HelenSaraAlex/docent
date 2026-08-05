"""Impact analysis (12_MEM_B.MD §P1) — owner: B. The query pipeline in reverse,
80% a re-shoot of `validation_service.py`.

DIRECTION (deliberately named to be unambiguous, same discipline as validation):
  base_document_id   -- the doc we READ CHANGED units FROM (the changed policy)
  target_document_id -- the doc we RETRIEVE EVIDENCE FROM and judge (the design /
                         product KB — the thing that may now be out of date)

Unlike `validate`, the question is not "is this compliant" but "what has to
change": a unit here is `impacted`, `no_change`, or `unclear` — never
"violation"/"compliant". `unclear` carries the same guarantee validation's does:
absence of evidence is NEVER treated as impact.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from backend.models.core import ContentType, DocumentManifest, SemanticUnit, iter_units
from backend.services import manifest_store
from backend.services.query_service import SNIPPET_CHARS, Timer
from embeddings.base import get_provider
from llm import claude_client
from vector_store.base import Hit, get_store

log = logging.getLogger(__name__)

CHANGE_TYPES = (ContentType.VALIDATION_RULE, ContentType.EXCEPTION,
                ContentType.SPECIFICATION, ContentType.DEFINITION)
MAX_WORKERS = 4
EVIDENCE_TOP_N = 5
NO_PRIOR_VERSION_NOTE = "no prior version available; treated all typed units as changes"

STATUS_ORDER = {"impacted": 0, "unclear": 1, "no_change": 2}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
VALID_STATUS = set(STATUS_ORDER)
VALID_SEVERITY = set(SEVERITY_ORDER)

JUDGE_SYSTEM = """You assess whether a design document's current content already accounts for a \
changed policy unit, using ONLY the excerpts provided.

Decide:
- "impacted"  — an excerpt describes design that no longer satisfies the policy unit, or is
                silent where the policy now requires something explicit
- "no_change" — an excerpt already satisfies it
- "unclear"   — the excerpts do not address it. Use this rather than guessing; absence of
                evidence is NOT absence of impact.

Return JSON: {"status": "...", "severity": "high"|"medium"|"low",
              "required_change": "<the concrete design change, imperative, <=2 sentences, or \
empty string when no_change>",
              "explanation": "<=2 sentences quoting the decisive wording>",
              "cited": [<excerpt numbers you relied on>]}
severity: high when the policy unit is mandatory ("must"/"shall") and unmet; medium when partial
or unclear on a mandatory unit; low otherwise."""


# --------------------------------------------------------------------------- #
# change selection
# --------------------------------------------------------------------------- #

def select_changes(manifest: DocumentManifest, max_units: int,
                    changed_unit_ids: list[str] | None = None,
                    ) -> tuple[list[SemanticUnit], list[str]]:
    """changed_unit_ids (from a source refresh) wins: that is a true delta, so it
    carries NO notes. Otherwise every typed unit, with a note that a full scan was
    substituted for a delta — never silently pretend a full scan IS a delta."""
    units = iter_units(manifest)
    if changed_unit_ids:
        wanted = set(changed_unit_ids)
        picked = [u for u in units if u.id in wanted]
        return picked[:max_units], []
    typed = [u for u in units if u.content_type in CHANGE_TYPES]
    return typed[:max_units], [NO_PRIOR_VERSION_NOTE]


# --------------------------------------------------------------------------- #
# judging one change
# --------------------------------------------------------------------------- #

def _meta(h: Hit, key: str) -> str:
    v = (h.metadata or {}).get(key, "")
    return "" if v is None else str(v)


def _evidence_block(i: int, h: Hit) -> str:
    return f"[{i}] (§ {_meta(h, 'section_path')} | {_meta(h, 'heading')}) {h.content}"


def _judge_prompt(change: SemanticUnit, base_title: str, target_title: str,
                   evidence: list[Hit]) -> str:
    blocks = "\n".join(_evidence_block(i, h) for i, h in enumerate(evidence, 1)) \
        or "(no excerpt in the target document was relevant to this change)"
    return (f'CHANGED POLICY UNIT (from "{base_title}", § {change.section_path}):\n'
            f'{change.content}\n\n'
            f'CURRENT DESIGN EXCERPTS (from "{target_title}"):\n{blocks}')


def _citation(h: Hit) -> dict:
    return {
        "unit_id": h.unit_id,
        "section_path": _meta(h, "section_path"),
        "heading": _meta(h, "heading"),
        "snippet": h.content[:SNIPPET_CHARS].strip(),
        "score": round(float(h.score), 4),
    }


def _coerce(verdict: Any) -> tuple[str, str, str, str, list[int]]:
    if not isinstance(verdict, dict):
        raise ValueError(f"judge returned {type(verdict).__name__}, expected object")
    status = str(verdict.get("status", "")).strip().lower()
    if status not in VALID_STATUS:
        status = "unclear"                          # never guess impacted or no_change
    severity = str(verdict.get("severity", "")).strip().lower()
    if severity not in VALID_SEVERITY:
        severity = "low" if status == "no_change" else "medium"
    required_change = str(verdict.get("required_change", "")).strip()
    cited = [int(c) for c in (verdict.get("cited") or []) if str(c).strip().lstrip("-").isdigit()]
    explanation = str(verdict.get("explanation", "")).strip() or "no explanation returned"
    return status, severity, required_change, explanation, cited


def _row(change: SemanticUnit, evidence: list[Hit], status: str, severity: str,
          required_change: str, explanation: str, cited: list[int]) -> dict:
    picked = [h for i, h in enumerate(evidence, 1) if i in set(cited)] or evidence
    if status == "unclear" and not cited:
        picked = evidence                            # show what we looked at, even inconclusive
    return {
        "change_unit_id": change.id,
        "change_section_path": change.section_path,
        "change_text": change.content,
        "status": status,
        "severity": severity,
        "required_change": required_change,
        "explanation": explanation,
        "evidence_citations": [_citation(h) for h in picked],
    }


def _assess(change: SemanticUnit, change_vec: list[float], base_title: str,
            target_title: str, target_document_id: str) -> tuple[dict, dict]:
    """One changed unit -> (row, usage). Never raises: one bad row must not void the report."""
    evidence: list[Hit] = []
    try:
        evidence = get_store().query(
            change_vec, top_n=EVIDENCE_TOP_N,
            where={"document_id": {"$eq": target_document_id}})
        text, usage = claude_client.complete(
            _judge_prompt(change, base_title, target_title, evidence),
            system=JUDGE_SYSTEM, max_tokens=512, json_mode=True)
        status, severity, required_change, explanation, cited = _coerce(
            claude_client.extract_json(text))
        return _row(change, evidence, status, severity, required_change, explanation, cited), usage
    except Exception as e:      # noqa: BLE001 — degrade this one row, keep the report
        log.warning("[impact] change %s failed: %s: %s", change.id, type(e).__name__, e)
        return (_row(change, evidence, "unclear", "medium", "",
                     f"assessment failed: {type(e).__name__}: {e}", []),
                {"prompt_tokens": 0, "completion_tokens": 0, "total": 0})


# --------------------------------------------------------------------------- #
# the report
# --------------------------------------------------------------------------- #

def _sort_key(row: dict) -> tuple[int, int, str]:
    return (STATUS_ORDER.get(row["status"], 9),
            SEVERITY_ORDER.get(row["severity"], 9),
            row.get("change_section_path", ""))


def analyze_impact(base_document_id: str, target_document_id: str, max_units: int = 20,
                    changed_unit_ids: list[str] | None = None) -> dict:
    """base_document_id   -- doc we READ CHANGED units FROM (the changed policy)
       target_document_id -- doc we RETRIEVE EVIDENCE FROM and judge (the design KB)
    """
    t = Timer()
    max_units = max(1, min(int(max_units or 20), 20))

    base_m = manifest_store.read(base_document_id)
    target_m = manifest_store.read(target_document_id)
    changes, notes = select_changes(base_m, max_units, changed_unit_ids)

    log.info("[impact] base_document_id=%s (%d changes) target_document_id=%s",
             base_document_id, len(changes), target_document_id)

    rows: list[dict] = []
    usages: list[dict] = []
    if changes:
        # One batched embed call, same reasoning as validate(): sentence-transformers
        # is far happier with one call than with four threads each calling it.
        vecs = get_provider().embed([c.content for c in changes])
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            for row, usage in pool.map(
                lambda pair: _assess(pair[0], pair[1], base_m.title,
                                     target_m.title, target_document_id),
                list(zip(changes, vecs)),
            ):
                rows.append(row)
                usages.append(usage)

    rows.sort(key=_sort_key)
    summary = {"total": len(rows),
               "impacted": sum(1 for r in rows if r["status"] == "impacted"),
               "unclear": sum(1 for r in rows if r["status"] == "unclear"),
               "no_change": sum(1 for r in rows if r["status"] == "no_change")}

    return {
        "base_document_id": base_document_id,
        "base_title": base_m.title,
        "target_document_id": target_document_id,
        "target_title": target_m.title,
        "summary": summary,
        "notes": notes,
        "rows": rows,
        "token_usage": claude_client.merge_usage(*usages) if usages else
                       {"prompt_tokens": 0, "completion_tokens": 0, "total": 0},
        "timing_ms": {"total": t.result()["total"]},
    }
