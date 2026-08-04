"""SKILL.md synthesis, map-reduce over sections — owner: M1 (Day 2).

MAP: digest each top-level section into concepts / terminology / rules / procedures /
examples / pitfalls (one Claude call per section, small sections batched, hard cap of
MAX_MAP_CALLS calls).
REDUCE: feed every digest + `templates/skill.md.j2` to Claude once for the final SKILL.md.

Fixed skill sections (design doc §10.1): Domain Overview · Key Concepts · Terminology ·
Workflows · Constraints & Validation Rules · Examples · Best Practices · Common Mistakes ·
References. Content types map naturally: Definition->Terminology,
ValidationRule/Exception->Constraints, Warning->Common Mistakes, Example->Examples,
Procedure->Workflows, Specification->Key Concepts.

Three guardrails, because this runs live on stage:
  * the reduce prompt is capped at ~REDUCE_TOKEN_CAP tokens, dropping the lowest-value
    digests (the ones made mostly of `Overview` units) first;
  * invalid frontmatter is retried once with a corrective instruction;
  * if the reduce call fails outright, a **deterministic** SKILL.md is assembled from the
    digests. An ugly-but-real skill beats a spinner on stage. The same path covers a MAP
    failure — digests are then built from the typed units directly, no LLM at all.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from jinja2 import Template

from backend.models.core import ContentType, DocumentManifest, Section, SemanticUnit, iter_units
from llm.claude_client import complete, extract_json, merge_usage

log = logging.getLogger(__name__)

TEMPLATE_PATH = Path(__file__).with_name("templates") / "skill.md.j2"

MAX_MAP_CALLS = 12              # a 200-section document must not fan out to 200 calls
MAP_GROUP_TOKENS = 12_000       # target content size per MAP call
REDUCE_TOKEN_CAP = 60_000       # design doc: keep the reduce prompt inside the window
MAP_MAX_TOKENS = 3_000
REDUCE_MAX_TOKENS = 8_000
NOT_COVERED = "_Not covered in the source document._"

DIGEST_KEYS = ("concepts", "terminology", "rules", "procedures", "examples", "pitfalls")

MAP_SYSTEM = ("You distil source documents into reusable domain knowledge. You never invent "
              "facts: every item you output must be supported by the text you were given.")
REDUCE_SYSTEM = ("You write Claude Agent Skills: dense, instructional markdown that teaches a "
                 "model a domain. You never invent domain knowledge.")

MAP_PROMPT = """You are distilling a source document into reusable domain knowledge.

SECTION: {section_path} — {heading}
UNITS (each tagged with its content type and citation path):
{units}

Extract, using ONLY the text above:
- concepts:    key ideas a newcomer must understand (name + 1-2 sentence explanation)
- terminology: term -> precise definition (only terms actually defined in the text)
- rules:       constraints/validation rules, stated imperatively, each with its section_path
- procedures:  step sequences, ordered
- examples:    concrete examples, verbatim where short
- pitfalls:    warnings, exceptions, common mistakes

Return strict JSON with exactly those six keys, each a list. Omit anything not supported by \
the text. Never invent domain knowledge that is not present above.
Use objects: concepts [{{"name","explanation","section_path"}}], terminology \
[{{"term","definition","section_path"}}], rules [{{"rule","section_path","severity"}}], \
procedures [{{"name","steps":[],"section_path"}}], examples [{{"text","section_path"}}], \
pitfalls [{{"text","section_path"}}]."""

REDUCE_PROMPT = """You are writing a Claude Agent Skill that teaches the domain "{domain}".
Below are structured digests of every section of the source document "{title}".

{digests_json}

Write a single SKILL.md following EXACTLY this section order and heading levels:
{template}

Requirements:
- Start with YAML frontmatter: name, description, domain, type: knowledge, source_document, \
version.
  `description` must be one sentence stating when an agent should load this skill.
- Use name: {domain}, domain: {domain}, source_document: {source_document}, version: {version}.
- Merge duplicates across sections; resolve contradictions by preferring the more specific \
statement.
- Every rule and constraint keeps its `(§ section_path)` citation inline.
- Terminology as a markdown table: | Term | Definition |.
- Be dense and instructional. This teaches a model, not a human reader — no filler, no \
"in conclusion".
- Content-type mapping: Definition->Terminology, ValidationRule/Exception->Constraints & \
Validation Rules, Warning->Common Mistakes, Example->Examples, Procedure->Workflows, \
Specification->Key Concepts.
- If a template section has no supporting content, write "{not_covered}" and move on. \
Never fabricate.
Output only the SKILL.md, starting with `---`. No commentary."""

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)
REQUIRED_FRONTMATTER = ("name", "description", "domain", "type", "source_document", "version")


# --------------------------------------------------------------------------- #
# public entry point
# --------------------------------------------------------------------------- #
def generate_skill_md(manifest: DocumentManifest, domain: str,
                      version: int = 1) -> tuple[str, dict]:
    """-> (skill_md, {concept_count, token_usage, digest_count, degraded})"""
    units = iter_units(manifest)
    if not units:
        raise ValueError(f"document {manifest.id} has no units — ingest it before generating")

    groups = _plan_groups(manifest, units)
    digests: list[dict] = []
    usages: list[dict] = []
    degraded: list[str] = []

    for label, heading, group_units in groups:
        digest, usage, note = _map_section(label, heading, group_units)
        digests.append(digest)
        usages.append(usage)
        if note:
            degraded.append(note)

    concept_count = sum(len(d.get(k) or []) for d in digests
                        for k in ("concepts", "terminology", "rules"))

    skill_md, reduce_usage, reduce_note = _reduce(manifest, domain, digests, version)
    usages.append(reduce_usage)
    if reduce_note:
        degraded.append(reduce_note)

    stats = {"concept_count": concept_count,
             "token_usage": merge_usage(*usages),
             "digest_count": len(digests),
             "degraded": degraded}
    log.info("[skill] document_id=%s domain=%s digests=%d concepts=%d tokens=%s degraded=%s",
             manifest.id, domain, len(digests), concept_count,
             stats["token_usage"].get("total"), degraded or "-")
    return skill_md, stats


# --------------------------------------------------------------------------- #
# MAP
# --------------------------------------------------------------------------- #
def _plan_groups(manifest: DocumentManifest,
                 units: list[SemanticUnit]) -> list[tuple[str, str, list[SemanticUnit]]]:
    """One group per top-level section, small neighbours batched, at most MAX_MAP_CALLS."""
    by_section: list[tuple[str, str, list[SemanticUnit]]] = []
    for root in manifest.sections:
        ids = {s.id for s in _walk(root)}
        group = [u for u in units if u.section_id in ids]
        if group:
            by_section.append((root.path, root.heading, group))
    if not by_section:      # flat document: every unit hangs off nothing we can group by
        by_section = [(manifest.title or manifest.id, manifest.title or "Document", units)]

    # Batch neighbours until the group is big enough to be worth a call.
    batched: list[tuple[str, str, list[SemanticUnit]]] = []
    for path, heading, group in by_section:
        size = sum(u.token_count for u in group)
        if batched and size < MAP_GROUP_TOKENS // 3:
            ppath, pheading, pgroup = batched[-1]
            if sum(u.token_count for u in pgroup) + size <= MAP_GROUP_TOKENS:
                batched[-1] = (f"{ppath}; {path}", f"{pheading}; {heading}", pgroup + group)
                continue
        batched.append((path, heading, group))

    # Still too many sections: fold from the end until we are inside the call cap.
    while len(batched) > MAX_MAP_CALLS:
        path, heading, group = batched.pop()
        ppath, pheading, pgroup = batched[-1]
        batched[-1] = (f"{ppath}; {path}", f"{pheading}; {heading}", pgroup + group)
    return batched


def _map_section(section_path: str, heading: str,
                 units: list[SemanticUnit]) -> tuple[dict, dict, str]:
    rendered = "\n".join(f"[{u.content_type.value}] ({u.section_path}) {u.content}"
                         for u in units)
    prompt = MAP_PROMPT.format(section_path=section_path, heading=heading, units=rendered)
    try:
        text, usage = complete(prompt, system=MAP_SYSTEM, max_tokens=MAP_MAX_TOKENS,
                               json_mode=True)
        digest = _normalise(extract_json(text), section_path, heading)
        return digest, usage, ""
    except Exception as e:      # noqa: BLE001 — a dead API key must not kill the demo
        log.warning("[skill] MAP failed for %s (%s: %s) — using typed units directly",
                    section_path, type(e).__name__, e)
        return _digest_from_units(section_path, heading, units), {}, \
            f"section '{section_path}' digested without the LLM"


def _digest_from_units(section_path: str, heading: str,
                       units: list[SemanticUnit]) -> dict:
    """Deterministic digest: the content_type mapping applied without an LLM.

    This is what makes the skill path survive a dead API key (cut-line #4's cousin) —
    every unit is already typed by the enricher or by `heuristic_type`.
    """
    d = _empty_digest(section_path, heading)
    for u in units:
        text = " ".join(u.content.split())
        item = {"section_path": u.section_path}
        t = u.content_type
        if t == ContentType.DEFINITION:
            term, definition = _split_definition(text)
            d["terminology"].append({**item, "term": _term_of(term, u),
                                     "definition": definition.strip(" .")})
        elif t in (ContentType.VALIDATION_RULE, ContentType.EXCEPTION):
            d["rules"].append({**item, "rule": text,
                               "severity": "high" if t == ContentType.VALIDATION_RULE
                               else "medium"})
        elif t == ContentType.PROCEDURE:
            d["procedures"].append({**item, "name": u.heading or "Procedure",
                                    "steps": _steps_of(text)})
        elif t == ContentType.EXAMPLE:
            d["examples"].append({**item, "text": text})
        elif t == ContentType.WARNING:
            d["pitfalls"].append({**item, "text": text})
        elif t in (ContentType.SPECIFICATION, ContentType.FAQ):
            d["concepts"].append({**item, "name": u.heading or u.section_path,
                                  "explanation": text})
        else:                                   # Overview — the lowest-value material
            d["concepts"].append({**item, "name": u.heading or u.section_path,
                                  "explanation": text, "_overview": True})
    return d


_DEF_MARKER = re.compile(
    r"\b(?:means|is defined as|are defined as|refers to|denotes|shall mean)\b", re.I)


def _split_definition(text: str) -> tuple[str, str]:
    """`Value Date means the date on which ...` -> ("Value Date", "the date on which ...")."""
    m = _DEF_MARKER.search(text)
    if not m:
        return "", text
    # Strip a leading clause number so the term is the term, not "2.1 Value Date".
    term = re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*", "", text[:m.start()]).strip(" ,:;")
    return term, text[m.end():].strip() or text


def _term_of(candidate: str, u: SemanticUnit) -> str:
    words = candidate.split()
    if 0 < len(words) <= 6:
        return candidate.strip(" .")
    return (u.heading or candidate[:40]).strip(" .")


def _steps_of(text: str) -> list[str]:
    parts = re.split(r"(?:^|\s)\d+[.)]\s+", text)
    steps = [p.strip() for p in parts[1:] if p.strip()]
    return steps or [text]


# --------------------------------------------------------------------------- #
# REDUCE
# --------------------------------------------------------------------------- #
def _reduce(manifest: DocumentManifest, domain: str, digests: list[dict],
            version: int) -> tuple[str, dict, str]:
    capped, dropped = _cap_digests(digests)
    payload = _json_dumps(capped)
    prompt = REDUCE_PROMPT.format(
        domain=domain, title=manifest.title or manifest.id, digests_json=payload,
        template=_skeleton(), source_document=manifest.id, version=version,
        not_covered=NOT_COVERED)

    usages: list[dict] = []
    note = f"{dropped} low-value digest item(s) dropped to fit the context window" if dropped else ""
    for attempt in (1, 2):
        try:
            text, usage = complete(prompt if attempt == 1 else prompt + _CORRECTION,
                                   system=REDUCE_SYSTEM, max_tokens=REDUCE_MAX_TOKENS)
            usages.append(usage)
            skill_md = _strip_fences(text)
            problem = _frontmatter_problem(skill_md)
            if not problem:
                return skill_md, merge_usage(*usages), note
            log.warning("[skill] REDUCE attempt %d returned invalid frontmatter: %s",
                        attempt, problem)
        except Exception as e:      # noqa: BLE001
            log.warning("[skill] REDUCE attempt %d failed: %s: %s", attempt, type(e).__name__, e)
    fallback = render_deterministic(manifest, domain, digests, version)
    return fallback, merge_usage(*usages), \
        (note + "; " if note else "") + "skill assembled deterministically (no LLM reduce)"


_CORRECTION = ("\n\nYour previous answer did not start with valid YAML frontmatter. Output the "
               "whole SKILL.md again, starting with a line containing only `---`, then the keys "
               "name, description, domain, type, source_document, version.")


def _cap_digests(digests: list[dict]) -> tuple[list[dict], int]:
    """Trim to REDUCE_TOKEN_CAP, dropping `Overview`-derived concepts first."""
    trimmed = [dict(d, **{k: list(d.get(k) or []) for k in DIGEST_KEYS}) for d in digests]
    dropped = 0

    def size() -> int:
        return _approx_tokens(_json_dumps(trimmed))

    # Pass 1: the Overview filler.
    for d in trimmed:
        if size() <= REDUCE_TOKEN_CAP:
            break
        keep = [c for c in d["concepts"] if not c.get("_overview")]
        dropped += len(d["concepts"]) - len(keep)
        d["concepts"] = keep

    # Pass 2: still over — shed the least load-bearing lists, rules last.
    for key in ("examples", "concepts", "procedures", "pitfalls", "terminology", "rules"):
        for d in trimmed:
            while size() > REDUCE_TOKEN_CAP and d[key]:
                d[key].pop()
                dropped += 1
    for d in trimmed:
        for c in d["concepts"]:
            c.pop("_overview", None)
    if dropped:
        log.warning("[skill] reduce prompt capped: dropped %d digest item(s)", dropped)
    return trimmed, dropped


def render_deterministic(manifest: DocumentManifest, domain: str, digests: list[dict],
                         version: int = 1) -> str:
    """Assemble a real SKILL.md from the digests with no LLM call at all."""
    merged = _merge_digests(digests)
    concepts = [c for c in merged["concepts"] if not c.get("_overview")] or merged["concepts"]
    overview_bits = [c["explanation"] for c in merged["concepts"] if c.get("_overview")][:3]
    title = manifest.title or domain

    body = {
        "name": domain,
        "description": (f"Load when answering questions about {title} — "
                        f"terminology, constraints and procedures from the source document."),
        "domain": domain,
        "source_document": manifest.id,
        "version": version,
        "title": title,
        "overview": " ".join(overview_bits) or
                    f"Domain knowledge compiled from \"{title}\" "
                    f"({len(_sections(manifest))} sections, {len(iter_units(manifest))} units).",
        "concepts": _bullets(f"**{c.get('name','')}** — {c.get('explanation','')}"
                             f"{_cite(c)}" for c in concepts),
        "terminology": _table(merged["terminology"]),
        "workflows": _workflows(merged["procedures"]),
        "constraints": _bullets(f"{r.get('rule','')}{_cite(r)}" for r in merged["rules"]),
        "examples": _bullets(f"{e.get('text','')}{_cite(e)}" for e in merged["examples"]),
        "best_practices": _bullets(f"{r.get('rule','')}{_cite(r)}"
                                   for r in merged["rules"][:8]),
        "common_mistakes": _bullets(f"{p.get('text','')}{_cite(p)}"
                                    for p in merged["pitfalls"]),
        "references": _bullets(f"§ {s.path} — {s.heading}" for s in _sections(manifest)[:60]),
    }
    return Template(_template_text(), keep_trailing_newline=True).render(**body)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _empty_digest(section_path: str, heading: str) -> dict:
    d: dict = {"section_path": section_path, "heading": heading}
    d.update({k: [] for k in DIGEST_KEYS})
    return d


def _normalise(raw: object, section_path: str, heading: str) -> dict:
    """Accept whatever the model returned and coerce it into the digest shape."""
    d = _empty_digest(section_path, heading)
    if isinstance(raw, list):
        raw = {"concepts": raw}
    if not isinstance(raw, dict):
        return d
    text_key = {"concepts": "explanation", "terminology": "definition", "rules": "rule",
                "procedures": "name", "examples": "text", "pitfalls": "text"}
    for key in DIGEST_KEYS:
        items = raw.get(key) or []
        if isinstance(items, dict):         # {"term": "definition", ...}
            items = [{"term": k, "definition": v} for k, v in items.items()]
        if not isinstance(items, list):
            items = [items]
        for item in items:
            if isinstance(item, str):
                item = {text_key[key]: item}
            if not isinstance(item, dict):
                continue
            item.setdefault("section_path", section_path)
            if key == "concepts":
                item.setdefault("name", item.get("term") or heading)
                item.setdefault("explanation", item.get("text", ""))
            if key == "terminology":
                item.setdefault("term", item.get("name") or "")
                item.setdefault("definition", item.get("text", ""))
            if key == "procedures":
                steps = item.get("steps") or []
                item["steps"] = [str(s) for s in steps] if isinstance(steps, list) else [str(steps)]
            d[key].append(item)
    return d


def _merge_digests(digests: list[dict]) -> dict:
    out: dict = {k: [] for k in DIGEST_KEYS}
    seen: dict[str, set[str]] = {k: set() for k in DIGEST_KEYS}
    for d in digests:
        for k in DIGEST_KEYS:
            for item in d.get(k) or []:
                # Dedupe on the *content*, not on the citation: the same definition
                # restated in an annex is one term, not two rows.
                key = _dedupe_key(item)
                if key in seen[k]:
                    continue
                seen[k].add(key)
                out[k].append(item)
    return out


def _dedupe_key(item: dict) -> str:
    parts = [str(item.get(f, "")) for f in
             ("term", "definition", "rule", "text", "name", "explanation")]
    parts += [str(s) for s in (item.get("steps") or [])]
    return " ".join(" ".join(parts).lower().split())[:240]


def _cite(item: dict) -> str:
    path = item.get("section_path")
    return f" (§ {path})" if path else ""


def _bullets(lines) -> str:
    rows = [f"- {' '.join(str(x).split())}" for x in lines if str(x).strip(" -—")]
    return "\n".join(rows) if rows else NOT_COVERED


def _table(terms: list[dict]) -> str:
    rows = [(t.get("term", "").strip(), " ".join(str(t.get("definition", "")).split()))
            for t in terms]
    rows = [(t, d) for t, d in rows if t and d]
    if not rows:
        return NOT_COVERED
    out = ["| Term | Definition |", "| --- | --- |"]
    out += ["| " + _cell(t) + " | " + _cell(d) + " |" for t, d in rows]
    return "\n".join(out)


def _cell(text: str) -> str:
    return str(text).replace("|", r"\|")


def _workflows(procedures: list[dict]) -> str:
    if not procedures:
        return NOT_COVERED
    out: list[str] = []
    for p in procedures:
        out.append(f"**{p.get('name', 'Procedure')}**{_cite(p)}")
        for i, step in enumerate(p.get("steps") or [], start=1):
            out.append(f"{i}. {' '.join(str(step).split())}")
        out.append("")
    return "\n".join(out).strip()


def _sections(manifest: DocumentManifest) -> list[Section]:
    out: list[Section] = []
    for root in manifest.sections:
        out.extend(_walk(root))
    return out


def _walk(section: Section) -> list[Section]:
    out = [section]
    for c in section.children:
        out.extend(_walk(c))
    return out


def _template_text() -> str:
    return TEMPLATE_PATH.read_text(encoding="utf-8")


def _skeleton() -> str:
    """The template with its placeholders removed — the shape the REDUCE prompt asks for."""
    text = re.sub(r"\{\{[^}]*\}\}", "", _template_text())
    return "\n".join(line for line in text.splitlines() if line.strip() or True).strip() + "\n"


def _frontmatter_problem(skill_md: str) -> str:
    m = FRONTMATTER_RE.match(skill_md)
    if not m:
        return "no YAML frontmatter block"
    keys = {line.split(":", 1)[0].strip() for line in m.group(1).splitlines() if ":" in line}
    missing = [k for k in REQUIRED_FRONTMATTER if k not in keys]
    return f"missing frontmatter keys: {', '.join(missing)}" if missing else ""


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*\n", "", t)
        t = re.sub(r"\n```\s*$", "", t)
    return t.strip() + "\n"


def _json_dumps(obj: object) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False, indent=1, default=str)


def _approx_tokens(text: str) -> int:
    try:
        from parser.segmenter import count_tokens
        return count_tokens(text)
    except Exception:       # noqa: BLE001
        return max(1, len(text) // 4)
