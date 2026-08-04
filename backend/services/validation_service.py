"""Cross-document validation (design doc §18) — owner: M3. The query pipeline in reverse.

Response shape is FROZEN in contract §8.3 (it drives Tab 4).

DIRECTION (frozen, deliberately named to be unambiguous):
  rules_document_id   -- the doc we READ ValidationRule/Exception units FROM (the checklist)
  checked_document_id -- the doc we RETRIEVE EVIDENCE FROM and judge (the policy)

A Relationship {type:"validates", target_document_id: X} on document B means
rules_document_id = B, checked_document_id = X. With the fixtures:
rules = bbb222 (checklist), checked = aaa111 (policy). This is the one thing
everyone gets backwards — read contract §7 before touching this or its UI.

A rule with no relevant section in the checked doc is `unclear`, never a false
fail: absence of evidence is NEVER a violation. That single rule is what keeps the
report from being a wall of false positives.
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

RULE_TYPES = (ContentType.VALIDATION_RULE, ContentType.EXCEPTION)
MAX_WORKERS = 4                 # 20 rules / 4 workers ~= 20s: a tolerable on-stage wait
EVIDENCE_TOP_N = 5
NO_TYPED_RULES_NOTE = "no typed rules found; treated all units as candidate rules"

STATUS_ORDER = {"violation": 0, "unclear": 1, "compliant": 2}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
VALID_STATUS = set(STATUS_ORDER)
VALID_SEVERITY = set(SEVERITY_ORDER)

JUDGE_SYSTEM = """You assess whether a policy satisfies a single compliance rule, using ONLY the text provided.

Decide:
- "compliant"  — an excerpt clearly satisfies the rule
- "violation"  — an excerpt clearly contradicts the rule, or the rule requires something an
                 excerpt explicitly excludes
- "unclear"    — the excerpts do not address the rule. Use this rather than guessing.
                 Absence of evidence is NEVER a violation.

Return JSON: {"status": "...", "severity": "high"|"medium"|"low",
              "cited": [<excerpt numbers you relied on>],
              "explanation": "<=2 sentences, concrete, quoting the decisive wording"}
severity: high if the rule is mandatory ("must"/"shall") and violated; medium if partially met
or unclear on a mandatory rule; low otherwise."""


# --------------------------------------------------------------------------- #
# rule selection
# --------------------------------------------------------------------------- #

def select_rules(manifest: DocumentManifest, max_rules: int) -> tuple[list[SemanticUnit], list[str]]:
    """Typed rules first; fall back to the biggest units and say so in `notes`."""
    units = iter_units(manifest)
    typed = [u for u in units if u.content_type in RULE_TYPES]
    if typed:
        return typed[:max_rules], []
    fallback = sorted(units, key=lambda u: (u.token_count or len(u.content)), reverse=True)
    return fallback[:max_rules], [NO_TYPED_RULES_NOTE]


# --------------------------------------------------------------------------- #
# judging one rule
# --------------------------------------------------------------------------- #

def _meta(h: Hit, key: str) -> str:
    v = (h.metadata or {}).get(key, "")
    return "" if v is None else str(v)


def _evidence_block(i: int, h: Hit) -> str:
    return f"[{i}] (§ {_meta(h, 'section_path')} | {_meta(h, 'heading')}) {h.content}"


def _judge_prompt(rule: SemanticUnit, rules_title: str, checked_title: str,
                  evidence: list[Hit]) -> str:
    blocks = "\n".join(_evidence_block(i, h) for i, h in enumerate(evidence, 1)) \
        or "(no excerpt in the checked document was relevant to this rule)"
    return (f'RULE (from "{rules_title}", § {rule.section_path}):\n{rule.content}\n\n'
            f'POLICY EXCERPTS (from "{checked_title}"):\n{blocks}')


def _citation(h: Hit) -> dict:
    return {
        "unit_id": h.unit_id,
        "section_path": _meta(h, "section_path"),
        "heading": _meta(h, "heading"),
        "snippet": h.content[:SNIPPET_CHARS].strip(),
        "score": round(float(h.score), 4),
    }


def _coerce(verdict: Any) -> tuple[str, str, str, list[int]]:
    if not isinstance(verdict, dict):
        raise ValueError(f"judge returned {type(verdict).__name__}, expected object")
    status = str(verdict.get("status", "")).strip().lower()
    if status not in VALID_STATUS:
        status = "unclear"                      # never guess a pass or a fail
    severity = str(verdict.get("severity", "")).strip().lower()
    if severity not in VALID_SEVERITY:
        severity = "low" if status == "compliant" else "medium"
    cited = [int(c) for c in (verdict.get("cited") or []) if str(c).strip().lstrip("-").isdigit()]
    explanation = str(verdict.get("explanation", "")).strip() or "no explanation returned"
    return status, severity, explanation, cited


def _row(rule: SemanticUnit, evidence: list[Hit], status: str, severity: str,
         explanation: str, cited: list[int]) -> dict:
    picked = [h for i, h in enumerate(evidence, 1) if i in set(cited)] or evidence
    if status == "unclear" and not cited:
        picked = evidence                       # show what we looked at, even when inconclusive
    return {
        "rule_unit_id": rule.id,
        "rule_section_path": rule.section_path,
        "rule_text": rule.content,
        "status": status,
        "severity": severity,
        "explanation": explanation,
        "evidence_citations": [_citation(h) for h in picked],
    }


def _assess(rule: SemanticUnit, rule_vec: list[float], rules_title: str,
            checked_title: str, checked_document_id: str) -> tuple[dict, dict]:
    """One rule -> (row, usage). Never raises: one bad rule must not void the report."""
    evidence: list[Hit] = []
    try:
        evidence = get_store().query(
            rule_vec, top_n=EVIDENCE_TOP_N,
            where={"document_id": {"$eq": checked_document_id}})
        text, usage = claude_client.complete(
            _judge_prompt(rule, rules_title, checked_title, evidence),
            system=JUDGE_SYSTEM, max_tokens=512, json_mode=True)
        status, severity, explanation, cited = _coerce(claude_client.extract_json(text))
        return _row(rule, evidence, status, severity, explanation, cited), usage
    except Exception as e:      # noqa: BLE001 — degrade this one row, keep the report
        log.warning("[validate] rule %s failed: %s: %s", rule.id, type(e).__name__, e)
        return (_row(rule, evidence, "unclear", "medium",
                     f"assessment failed: {type(e).__name__}: {e}", []),
                {"prompt_tokens": 0, "completion_tokens": 0, "total": 0})


# --------------------------------------------------------------------------- #
# the report
# --------------------------------------------------------------------------- #

def _sort_key(row: dict) -> tuple[int, int, str]:
    return (STATUS_ORDER.get(row["status"], 9),
            SEVERITY_ORDER.get(row["severity"], 9),
            row.get("rule_section_path", ""))


def validate(rules_document_id: str, checked_document_id: str,
             max_rules: int = 20) -> dict:
    """rules_document_id   -- doc we READ ValidationRule/Exception units FROM (the checklist)
       checked_document_id -- doc we RETRIEVE EVIDENCE FROM and judge (the policy)
    """
    t = Timer()
    max_rules = max(1, min(int(max_rules or 20), 20))

    rules_m = manifest_store.read(rules_document_id)
    checked_m = manifest_store.read(checked_document_id)
    rules, notes = select_rules(rules_m, max_rules)

    log.info("[validate] rules_document_id=%s (%d rules) checked_document_id=%s",
             rules_document_id, len(rules), checked_document_id)

    rows: list[dict] = []
    usages: list[dict] = []
    if rules:
        # Embed every rule in one batch: sentence-transformers is far happier with
        # one call than with four threads each calling it.
        vecs = get_provider().embed([r.content for r in rules])
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            for row, usage in pool.map(
                lambda pair: _assess(pair[0], pair[1], rules_m.title,
                                     checked_m.title, checked_document_id),
                list(zip(rules, vecs)),
            ):
                rows.append(row)
                usages.append(usage)

    rows.sort(key=_sort_key)
    summary = {"total": len(rows),
               "compliant": sum(1 for r in rows if r["status"] == "compliant"),
               "violation": sum(1 for r in rows if r["status"] == "violation"),
               "unclear": sum(1 for r in rows if r["status"] == "unclear")}

    return {
        "rules_document_id": rules_document_id,
        "rules_title": rules_m.title,
        "checked_document_id": checked_document_id,
        "checked_title": checked_m.title,
        "summary": summary,
        "notes": notes,
        "rows": rows,
        "token_usage": claude_client.merge_usage(*usages) if usages else
                       {"prompt_tokens": 0, "completion_tokens": 0, "total": 0},
        "timing_ms": {"total": t.result()["total"]},
    }
