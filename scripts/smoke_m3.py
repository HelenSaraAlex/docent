"""CP proof for the read path (query · validation · MCP). Owner: M3.

    python scripts/make_fixtures.py          # once, populates data/manifests/
    python scripts/smoke_m3.py               # offline: fake LLM, real embeddings + Chroma
    python scripts/smoke_m3.py --live        # real Claude calls (needs ANTHROPIC_API_KEY)
    python scripts/smoke_m3.py --dump-mcp    # also write data/fixtures/mcp/*.json

What it asserts, in order:

  1. build_where emits the three legal Chroma shapes and never `{}` or `$and:[one]`
  2. the three fixture docs index cleanly and every score is a 0-1 similarity
  3. query() matches contract §8.2 exactly (keys, citation subset, timings)
  4. filters.content_type visibly narrows retrieval (the typed-retrieval demo beat)
  5. the refusal path returns the exact string with citations == []
  6. validate() matches contract §8.3, direction rules=bbb222 -> checked=aaa111
  7. POST /query and POST /validate over HTTP — including that the request nesting
     is `filters.content_type`, the likeliest M3<->M4 integration bug
  8. all six MCP tools are registered, respond, and print nothing to stdout

Offline mode swaps `llm.claude_client.complete` for a scripted fake, so the whole
read path is verifiable without a key or a cent of spend. If the embedding model
cannot be loaded either (no HuggingFace reachable — CI, locked-down network), the
script falls back to a deterministic hashing vectorizer and says so: the shapes,
filters, citations and sort order are all still exercised end to end, only the
retrieval *quality* is meaningless. On a machine that ran contract §3.1 the real
model loads and this fallback never fires.
"""
from __future__ import annotations

import argparse
import ast
import asyncio
import hashlib
import io
import json
import math
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import settings                                 # noqa: E402
from backend.models.core import iter_units                          # noqa: E402
from backend.services import manifest_store                         # noqa: E402
from embeddings.base import embed_text, get_provider                # noqa: E402
from enrichment.enricher import enrich_units                        # noqa: E402
from llm import claude_client                                       # noqa: E402
from vector_store.base import get_store                             # noqa: E402

SAMPLE, POLICY, RULES = "fixsample001", "aaa111", "bbb222"
NOT_FOUND = "Not found in the provided document."

QUERY_KEYS = {"answer", "citations", "retrieved_sections", "token_usage", "timing_ms"}
CITATION_KEYS = {"unit_id", "section_path", "heading", "content_type", "snippet", "score", "page"}
SECTION_KEYS = {"unit_id", "section_path", "heading", "content_type", "summary", "content",
                "score", "page"}
USAGE_KEYS = {"embedding_tokens", "prompt_tokens", "completion_tokens", "total"}
VALIDATE_KEYS = {"rules_document_id", "rules_title", "checked_document_id", "checked_title",
                 "summary", "notes", "rows", "token_usage", "timing_ms"}
ROW_KEYS = {"rule_unit_id", "rule_section_path", "rule_text", "status", "severity",
            "explanation", "evidence_citations"}

FAILURES: list[str] = []


def check(cond: bool, label: str, detail: str = "") -> bool:
    print(f"  {'ok  ' if cond else 'FAIL'} {label}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(label)
    return cond


# --------------------------------------------------------------------------- #
# fake LLM
# --------------------------------------------------------------------------- #

CALLS: list[dict] = []             # every fake LLM call, for prompt-content assertions
REAL_COMPLETE = claude_client.complete


def install_fake_llm() -> None:
    """Deterministic stand-in for Claude: answers cite [1][2], judges by keyword."""

    def fake_complete(prompt, system="", model=None, max_tokens=4096, json_mode=False):
        CALLS.append({"prompt": prompt, "system": system, "model": model,
                      "max_tokens": max_tokens, "json_mode": json_mode})
        if "!!boom!!" in prompt:                             # per-rule failure drill
            raise RuntimeError("simulated API failure")
        usage = {"prompt_tokens": len(prompt) // 4, "completion_tokens": 40}
        usage["total"] = usage["prompt_tokens"] + usage["completion_tokens"]
        if json_mode:                                       # the §18 judge
            rule = prompt.split("POLICY EXCERPTS")[0].lower()
            has_evidence = "(no excerpt" not in prompt
            if not has_evidence:
                body = {"status": "unclear", "severity": "medium", "cited": [],
                        "explanation": "No excerpt in the checked document addresses this rule."}
            elif "must" in rule or "shall" in rule:
                body = {"status": "violation", "severity": "high", "cited": [1],
                        "explanation": "The policy wording does not mandate what the rule requires."}
            else:
                body = {"status": "compliant", "severity": "low", "cited": [1, 2],
                        "explanation": "The policy states the same requirement."}
            return "```json\n" + json.dumps(body) + "\n```", usage
        if "zzz" in prompt.lower():                          # the refusal beat
            return "Not found in the provided document.", usage
        return "Field 32A must carry value date, currency and amount [1]. Amounts are " \
               "validated against the currency's decimal rules [2].", usage

    claude_client.complete = fake_complete                   # type: ignore[assignment]
    print("  (offline) llm.claude_client.complete replaced with a scripted fake")


# --------------------------------------------------------------------------- #
# indexing
# --------------------------------------------------------------------------- #

class HashingProvider:
    """Deterministic bag-of-words fallback. Same protocol, no model download."""

    name = "hashing-fallback"
    dim = 384

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for w in re.findall(r"[a-z0-9]+", (t or "").lower()):
                h = int(hashlib.md5(w.encode()).hexdigest()[:8], 16)
                v[h % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


def resolve_provider():
    """Real provider if the model is available, else the hashing fallback.

    Patched into the two services by name because they bound `get_provider` at
    import time (`from embeddings.base import get_provider`).
    """
    try:
        return get_provider()
    except Exception as e:      # noqa: BLE001
        from backend.services import query_service, validation_service

        p = HashingProvider()
        print(f"  ! embedding model unavailable ({type(e).__name__}) — "
              f"falling back to {p.name}; shapes are still verified, ranking quality is not")
        query_service.get_provider = lambda: p          # type: ignore[assignment]
        validation_service.get_provider = lambda: p     # type: ignore[assignment]
        return p


def index_fixtures() -> bool:
    provider, store = resolve_provider(), get_store()
    print(f"  provider={provider.name} dim={provider.dim} "
          f"enrich_enabled={settings.enrich_enabled} rerank_enabled={settings.rerank_enabled}")
    ok = True
    for doc_id in (SAMPLE, POLICY, RULES):
        if not manifest_store.exists(doc_id):
            ok = check(False, f"manifest {doc_id} present", "run python scripts/make_fixtures.py")
            continue
        m = manifest_store.read(doc_id)
        units = iter_units(m)
        enrich_units(units)
        store.upsert(units, provider.embed([embed_text(u) for u in units]),
                     {"title": m.title, "domain": m.domain, "source_format": m.source_format})
        ok &= check(len(store.list_unit_ids(doc_id)) == len(units),
                    f"indexed {doc_id} ({len(units)} units) {m.title!r}")
    return ok


# --------------------------------------------------------------------------- #
# 1 · build_where
# --------------------------------------------------------------------------- #

def test_build_where() -> None:
    from backend.services.query_service import build_where

    check(build_where(None, None) is None, "build_where(): no filters -> None")
    check(build_where(SAMPLE, None) == {"document_id": {"$eq": SAMPLE}},
          "build_where(): one filter -> bare condition")
    check(build_where(None, ["ValidationRule"]) == {"content_type": {"$in": ["ValidationRule"]}},
          "build_where(): types only -> $in, never $and:[one]")
    two = build_where(SAMPLE, ["ValidationRule", "Exception"])
    check(list(two) == ["$and"] and len(two["$and"]) == 2, "build_where(): two filters -> $and")
    check(build_where("", []) is None, "build_where(): empty strings -> None, never {}")


# --------------------------------------------------------------------------- #
# 3-5 · query
# --------------------------------------------------------------------------- #

def _shape_ok(r: dict, label: str) -> None:
    check(set(r) == QUERY_KEYS, f"{label}: §8.2 top-level keys", str(sorted(set(r) ^ QUERY_KEYS)))
    check(set(r["token_usage"]) == USAGE_KEYS, f"{label}: token_usage keys")
    u = r["token_usage"]
    check(u["total"] == u["embedding_tokens"] + u["prompt_tokens"] + u["completion_tokens"],
          f"{label}: token_usage.total sums")
    check("total" in r["timing_ms"], f"{label}: timing_ms.total present")
    for c in r["citations"]:
        check(set(c) == CITATION_KEYS, f"{label}: citation keys", str(sorted(set(c) ^ CITATION_KEYS)))
    for s in r["retrieved_sections"]:
        check(set(s) == SECTION_KEYS, f"{label}: section keys", str(sorted(set(s) ^ SECTION_KEYS)))
    check(all(0.0 <= s["score"] <= 1.0 for s in r["retrieved_sections"]),
          f"{label}: every score in 0-1 (contract §6: higher = better)")


def test_query() -> None:
    from backend.services import query_service

    r = query_service.query("what are the validation rules for field 32A?",
                            document_id=SAMPLE, top_k=5)
    print(f"    answer: {r['answer'][:100]!r}")
    print(f"    timing_ms: {json.dumps(r['timing_ms'])}")
    _shape_ok(r, "query")
    check(len(r["retrieved_sections"]) > 0, "query: retrieved something")
    ids = {s["unit_id"] for s in r["retrieved_sections"]}
    check(all(c["unit_id"] in ids for c in r["citations"]),
          "query: citations are a subset of retrieved_sections")
    markers = {int(n) for n in re.findall(r"\[(\d+)\]", r["answer"])}
    if markers and not query_service._is_refusal(r["answer"]):
        check(len(r["citations"]) == len(markers & set(range(1, len(r["retrieved_sections"]) + 1))),
              "query: citation count matches the [n] markers in the answer")
    check(all(s["content"] for s in r["retrieved_sections"]),
          "query: retrieved_sections carry full verbatim content ('show your work' panel)")
    return r


def test_typed_retrieval() -> None:
    from backend.services import query_service

    q = "what must be validated before a payment is released?"
    plain = query_service.query(q, document_id=SAMPLE, top_k=5)
    typed = query_service.query(q, document_id=SAMPLE,
                                content_types=["ValidationRule"], top_k=5)
    types = {s["content_type"] for s in typed["retrieved_sections"]}
    check(types <= {"ValidationRule"}, f"typed retrieval: only ValidationRule units come back",
          str(sorted(types)))
    a = [s["unit_id"] for s in plain["retrieved_sections"]]
    b = [s["unit_id"] for s in typed["retrieved_sections"]]
    check(a != b, "typed retrieval: filters.content_type visibly changes results")
    print(f"    unfiltered: {[s['content_type'] for s in plain['retrieved_sections']]}")
    print(f"    filtered:   {[s['content_type'] for s in typed['retrieved_sections']]}")


def test_refusal() -> None:
    from backend.services import query_service

    r = query_service.query("what is the zzz protocol for lunar settlement?",
                            document_id=SAMPLE, top_k=5)
    check(r["answer"] == "Not found in the provided document.",
          "refusal: exact contract string", repr(r["answer"])[:80])
    check(r["citations"] == [], "refusal: citations == [] (a cited refusal breaks trust)")
    _shape_ok(r, "refusal")

    t = query_service.Timer()
    e = query_service.empty_response(t, 4)
    check(e["answer"] == "Not found in the provided document." and e["retrieved_sections"] == [],
          "empty_response(): refusal string, no sections")
    _shape_ok(e, "empty_response")


# --------------------------------------------------------------------------- #
# 6 · validation
# --------------------------------------------------------------------------- #

def test_validate() -> dict:
    from backend.services import validation_service

    r = validation_service.validate(rules_document_id=RULES, checked_document_id=POLICY,
                                    max_rules=6)
    check(set(r) == VALIDATE_KEYS, "validate: §8.3 top-level keys",
          str(sorted(set(r) ^ VALIDATE_KEYS)))
    check(r["rules_document_id"] == RULES and r["checked_document_id"] == POLICY,
          "validate: direction — rules=bbb222 (checklist), checked=aaa111 (policy)")
    check(r["rules_title"] == "Compliance Checklist", f"validate: rules_title", r["rules_title"])
    check(r["checked_title"].lower().startswith("payments"), "validate: checked_title",
          r["checked_title"])
    check(isinstance(r["notes"], list), "validate: notes is a list (empty in the normal case)")
    check(r["summary"]["total"] == len(r["rows"]), "validate: summary.total == len(rows)")
    check(sum(r["summary"][k] for k in ("compliant", "violation", "unclear"))
          == r["summary"]["total"], "validate: summary counts add up")
    for row in r["rows"]:
        check(set(row) == ROW_KEYS, "validate: row keys", str(sorted(set(row) ^ ROW_KEYS)))
        check(row["status"] in {"compliant", "violation", "unclear"}, "validate: status enum")
        check(row["severity"] in {"high", "medium", "low"}, "validate: severity enum")
    order = [("violation", 0), ("unclear", 1), ("compliant", 2)]
    seq = [dict(order)[row["status"]] for row in r["rows"]]
    check(seq == sorted(seq), "validate: rows sorted violation -> unclear -> compliant")
    evidence_docs = {c["unit_id"] for row in r["rows"] for c in row["evidence_citations"]}
    policy_ids = set(get_store().list_unit_ids(POLICY))
    check(evidence_docs <= policy_ids,
          "validate: every evidence citation points into the CHECKED document")
    print(f"    summary: {json.dumps(r['summary'])}  notes={r['notes']}")
    print(f"    slowest path total={r['timing_ms']['total']}ms  tokens={r['token_usage']['total']}")
    return r


# --------------------------------------------------------------------------- #
# 6b · routes — the M3<->M4 integration surface
# --------------------------------------------------------------------------- #

def test_routes() -> None:
    """The nesting is `filters.content_type`, not a flat `content_types`.

    This is the single most likely M3<->M4 integration bug, so it gets a test that
    goes through HTTP rather than calling the service directly.
    """
    from fastapi.testclient import TestClient

    from backend.app import app

    c = TestClient(app)
    health = c.get("/api/health").json()
    check("query" in health["mounted"] and "validation" in health["mounted"],
          "routes: query + validation mounted", str(health["failed"]))

    r = c.post("/api/query", json={"question": "what must be validated before release?",
                                   "document_id": SAMPLE,
                                   "filters": {"content_type": ["ValidationRule"]},
                                   "top_k": 3})
    check(r.status_code == 200, "POST /api/query -> 200", r.text[:160])
    if r.status_code == 200:
        body = r.json()
        check(set(body) == QUERY_KEYS, "POST /api/query: §8.2 shape")
        types = {s["content_type"] for s in body["retrieved_sections"]}
        check(types <= {"ValidationRule"},
              "POST /api/query: filters.content_type reached the service", str(sorted(types)))

    check(c.post("/api/query", json={"question": "hi"}).status_code == 422,
          "POST /api/query: question shorter than 3 chars -> 422")
    check(c.post("/api/query", json={"question": "what rules apply", "top_k": 99}).status_code == 422,
          "POST /api/query: top_k > 20 -> 422")

    bad = c.post("/api/validate", json={"rules_document_id": "nosuchdoc",
                                        "checked_document_id": POLICY})
    check(bad.status_code == 404 and "rules_document_id" in bad.json().get("detail", ""),
          "POST /api/validate: 404 names WHICH document is missing", bad.text[:160])

    v = c.post("/api/validate", json={"rules_document_id": RULES,
                                      "checked_document_id": POLICY, "max_rules": 3})
    check(v.status_code == 200 and set(v.json()) == VALIDATE_KEYS,
          "POST /api/validate -> 200 with the §8.3 shape", v.text[:160])


# --------------------------------------------------------------------------- #
# 8 · guardrails: the paths a shape check cannot reach
# --------------------------------------------------------------------------- #

def test_prompts() -> None:
    """What we actually send to Claude. Grounding lives in the prompt, so test it."""
    from backend.services import query_service, validation_service

    answer_calls = [c for c in CALLS if not c["json_mode"]]
    judge_calls = [c for c in CALLS if c["json_mode"]]
    check(bool(answer_calls) and bool(judge_calls), "prompts: both call kinds were exercised")

    a = answer_calls[0]
    check(a["system"] == query_service.ANSWER_SYSTEM, "prompts: answer system prompt is §8's verbatim")
    check("ONLY the numbered excerpts" in a["system"] and NOT_FOUND in a["system"],
          "prompts: grounding + refusal instruction present")
    check(a["prompt"].startswith("QUESTION: ") and "\n\nEXCERPTS:\n" in a["prompt"],
          "prompts: user prompt is QUESTION / EXCERPTS")
    blocks = re.findall(r"^\[(\d+)\] \(§ ", a["prompt"], re.M)
    check(blocks == [str(i) for i in range(1, len(blocks) + 1)],
          "prompts: excerpts numbered [1..n] in order — citation markers depend on it", str(blocks))
    check("| type: " in a["prompt"], "prompts: excerpt header carries content_type")
    check(a["model"] == settings.answer_model, "prompts: answers use ANSWER_MODEL", str(a["model"]))

    j = judge_calls[0]
    check(j["system"] == validation_service.JUDGE_SYSTEM, "prompts: judge system prompt verbatim")
    check("Absence of evidence is NEVER a violation" in j["system"],
          "prompts: the §18 edge-case rule is in the judge prompt")
    check(j["prompt"].startswith('RULE (from "') and "POLICY EXCERPTS (from " in j["prompt"],
          "prompts: judge prompt names both documents")
    check(j["json_mode"] is True, "prompts: judge runs in json_mode")


def test_rerank() -> None:
    """The cross-encoder path itself — reachable without the 90MB download."""
    from backend.services import query_service
    from vector_store.base import Hit

    hits = [Hit(unit_id=f"u{i}", content=f"unit {i}", metadata={}, score=0.9 - i * 0.1)
            for i in range(3)]

    class FakeCE:
        def predict(self, pairs):
            return [-4.0, 6.0, 0.0][:len(pairs)]        # worst, best, middle

    query_service._CE, query_service._CE_FAILED = FakeCE(), False
    out, degraded = query_service.rerank("q", hits, top_k=3)
    check(degraded is False, "rerank: cross-encoder path not flagged degraded")
    check([h.unit_id for h in out] == ["u1", "u2", "u0"],
          "rerank: reorders by cross-encoder score, not cosine", str([h.unit_id for h in out]))
    check(all(0.0 <= h.score <= 1.0 for h in out),
          "rerank: logits normalized into 0-1 (M4 renders these)")
    check(out[0].score > 0.99 and out[2].score < 0.02, "rerank: sigmoid maps +6 -> ~1, -4 -> ~0",
          str([h.score for h in out]))
    check([h.unit_id for h in query_service.rerank("q", hits, top_k=2)[0]] == ["u1", "u2"],
          "rerank: honours top_k")

    class BoomCE:
        def predict(self, pairs):
            raise RuntimeError("cuda is on fire")

    query_service._CE = BoomCE()
    out, degraded = query_service.rerank("q", hits, top_k=2)
    check(degraded is True and [h.unit_id for h in out] == ["u0", "u1"],
          "rerank: predict failure -> cosine order, degraded=true")

    query_service._CE, query_service._CE_FAILED = None, True
    check(query_service.rerank("q", hits, 2)[1] is True, "rerank: unloadable model -> degraded")


def test_excerpt_budget() -> None:
    from backend.services import query_service
    from vector_store.base import Hit

    big = "x" * (query_service.MAX_EXCERPT_CHARS // 2)
    hits = [Hit(unit_id=f"u{i}", content=big, metadata={}, score=0.9 - i * 0.1) for i in range(5)]
    kept = query_service._fit_excerpts(hits)
    check(0 < len(kept) < len(hits), f"excerpt budget: oversized payload truncated ({len(kept)}/5)")
    check([h.unit_id for h in kept] == [f"u{i}" for i in range(len(kept))],
          "excerpt budget: drops the LOWEST-scoring hits, keeps the numbering prefix")
    small = [Hit(unit_id="u0", content="short", metadata={}, score=0.5)]
    check(query_service._fit_excerpts(small) == small, "excerpt budget: small payload untouched")


def test_client_retries() -> None:
    """claude_client's retry/backoff, without an API key or a real 429."""
    claude_client.BACKOFF_BASE_S = 1.0                       # no real sleeping

    class Boom(Exception):
        def __init__(self, code):
            super().__init__(f"http {code}")
            self.status_code = code

    class FakeResp:
        content = [type("B", (), {"text": '{"ok": true}'})()]
        usage = type("U", (), {"input_tokens": 11, "output_tokens": 7})()

    calls = {"n": 0}

    class FakeMessages:
        def create(self, **kw):
            calls["n"] += 1
            if calls["n"] < 3:
                raise Boom(429)
            return FakeResp()

    claude_client._client = lambda: type("C", (), {"messages": FakeMessages()})()
    text, usage = REAL_COMPLETE("hi")
    check(calls["n"] == 3 and usage == {"prompt_tokens": 11, "completion_tokens": 7, "total": 18},
          "client: retries a 429 twice then succeeds, usage summed", f"{calls['n']} calls {usage}")

    calls["n"] = 0

    class AlwaysBad:
        def create(self, **kw):
            calls["n"] += 1
            raise Boom(400)

    claude_client._client = lambda: type("C", (), {"messages": AlwaysBad()})()
    try:
        REAL_COMPLETE("hi")
        check(False, "client: a 400 raises LLMError without retrying")
    except claude_client.LLMError:
        check(calls["n"] == 1, "client: a 400 raises LLMError without retrying",
              f"{calls['n']} attempts")

    check(claude_client.merge_usage({"prompt_tokens": 1, "completion_tokens": 2, "total": 3},
                                    {"prompt_tokens": 4, "completion_tokens": 5, "total": 9})
          == {"prompt_tokens": 5, "completion_tokens": 7, "total": 12}, "client: merge_usage sums")

    for raw, want in [('{"a": 1}', {"a": 1}),
                      ('```json\n{"a": 1}\n```', {"a": 1}),
                      ('Sure! Here you go: [{"a": 1}] — hope that helps', [{"a": 1}]),
                      ('```\n{"a": {"b": [1,2]}}\n```', {"a": {"b": [1, 2]}})]:
        check(claude_client.extract_json(raw) == want, f"client: extract_json({raw[:24]!r}...)")
    for bad in ["", "no json here at all"]:
        try:
            claude_client.extract_json(bad)
            check(False, f"client: extract_json({bad!r}) raises ValueError")
        except ValueError:
            check(True, f"client: extract_json({bad!r}) raises ValueError")


def test_validation_resilience() -> None:
    """One failing rule must not void the report; an untyped checklist must warn."""
    from backend.models.core import ContentType
    from backend.services import validation_service

    rules_m = manifest_store.read(RULES)
    victim = iter_units(rules_m)[0]
    original = victim.content

    # Poison one rule so the judge call raises, then confirm only that row degrades.
    for s in rules_m.sections:
        for u in s.units:
            if u.id == victim.id:
                u.content = original + " !!boom!!"
    manifest_store.write(rules_m)
    try:
        r = validation_service.validate(RULES, POLICY, max_rules=4)
        failed = [x for x in r["rows"] if x["explanation"].startswith("assessment failed")]
        check(len(failed) == 1, f"resilience: exactly one row degraded ({len(failed)})")
        check(failed[0]["status"] == "unclear",
              "resilience: a failed assessment is unclear, never a violation")
        check(r["summary"]["total"] == len(r["rows"]) == 4,
              "resilience: the other rules still produced rows")
    finally:
        for s in rules_m.sections:
            for u in s.units:
                if u.id == victim.id:
                    u.content = original
        manifest_store.write(rules_m)

    # A checklist with no ValidationRule/Exception units -> fallback + note.
    untyped = manifest_store.read(POLICY).model_copy(deep=True)
    untyped.id = "untyped01"
    untyped.title = "Untyped Checklist"

    def untype(section) -> None:                  # recurse: the tree is nested
        for u in section.units:
            u.content_type = ContentType.OVERVIEW
            u.document_id = untyped.id
        for c in section.children:
            untype(c)

    for s in untyped.sections:
        untype(s)
    manifest_store.write(untyped)
    try:
        r = validation_service.validate("untyped01", POLICY, max_rules=3)
        check(validation_service.NO_TYPED_RULES_NOTE in r["notes"],
              "fallback: untyped checklist -> notes carries the amber-banner message", str(r["notes"]))
        check(len(r["rows"]) == 3, "fallback: still produced rows from the largest units")
    finally:
        manifest_store.delete("untyped01")

    check(validation_service.validate(RULES, POLICY, max_rules=99)["summary"]["total"] <= 20,
          "guardrail: max_rules is capped at 20 (the on-stage time budget)")


# --------------------------------------------------------------------------- #
# 7 · MCP
# --------------------------------------------------------------------------- #

def test_mcp(dump: bool) -> None:
    from mcp_server import server as mcp

    # AST, not grep: a docstring that merely *mentions* print() is not a bug.
    tree = ast.parse(Path(mcp.__file__).read_text(encoding="utf-8"))
    prints = [n.lineno for n in ast.walk(tree)
              if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "print"]
    check(not prints, "mcp: no print() call in server.py (stdout is the transport)",
          f"lines {prints}")
    check(not (Path(__file__).resolve().parents[1] / "mcp").exists(),
          "mcp: no top-level mcp/ directory shadowing the SDK (contract §2)")

    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    expected = {"query_document", "compress_document", "generate_skill",
                "search_registry", "load_skill", "validate_document"}
    check(names == expected, f"mcp: six tools registered", str(sorted(names ^ expected)))
    check(all(t.description and len(t.description) > 60 for t in tools),
          "mcp: every tool carries a real description (the schema is the agent's docs)")
    check(all(all(p.get("description") for p in t.inputSchema["properties"].values())
              for t in tools), "mcp: every parameter documented")

    calls = {
        "compress_document": {"document_id": SAMPLE},
        "query_document": {"question": "what are the validation rules for field 32A?",
                           "document_id": SAMPLE, "content_types": ["ValidationRule"], "top_k": 3},
        "validate_document": {"rules_document_id": RULES, "checked_document_id": POLICY,
                              "max_rules": 3},
        "generate_skill": {"document_id": SAMPLE, "domain": "swift-mt103"},
        "search_registry": {"query": "swift", "top_k": 5},
        "load_skill": {"domain": "swift-mt103"},
    }
    out_dir = Path(settings.fixtures_dir) / "mcp"
    for name, args in calls.items():
        buf = io.StringIO()
        with redirect_stdout(buf):               # anything printed here would corrupt stdio
            res = asyncio.run(mcp.call_tool(name, args))
        check(buf.getvalue() == "", f"mcp: {name} wrote nothing to stdout", repr(buf.getvalue())[:60])
        payload = json.loads(res[0].text)
        err = isinstance(payload, dict) and "error" in payload
        if name in {"generate_skill", "search_registry", "load_skill"}:
            # M1's Day-2 services; a NotImplementedError here is expected, not a failure.
            check(True, f"mcp: {name} responded ({'pending M1' if err else 'live'})")
        else:
            check(not err, f"mcp: {name} returned a result", str(payload)[:120])
        if dump:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{name}.json").write_text(res[0].text + "\n", encoding="utf-8")
    if dump:
        print(f"    wrote MCP transcript fixtures -> {out_dir}")

    bad = asyncio.run(mcp.call_tool("query_document", {}))
    check("error" in json.loads(bad[0].text), "mcp: missing required arg -> error payload, no crash")
    unknown = asyncio.run(mcp.call_tool("nope", {}))
    check("error" in json.loads(unknown[0].text), "mcp: unknown tool -> error payload, no crash")
    check(json.loads(asyncio.run(mcp.call_tool("compress_document",
          {"document_id": SAMPLE}))[0].text)["unit_count"] > 0,
          "mcp: compress_document returns an outline, not the whole manifest")


# --------------------------------------------------------------------------- #

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="use the real Claude API")
    ap.add_argument("--dump-mcp", action="store_true",
                    help="save each MCP tool's JSON to data/fixtures/mcp/")
    a = ap.parse_args(argv)

    print("\n=== 0 · setup")
    if a.live:
        if not settings.anthropic_api_key:
            print("  FAIL --live needs ANTHROPIC_API_KEY in .env")
            return 1
        print("  live mode: real Claude calls")
    else:
        install_fake_llm()
    if not index_fixtures():
        return 1

    print("\n=== 1 · build_where (Chroma's three legal shapes)")
    test_build_where()
    print("\n=== 2 · query pipeline (§8.2)")
    test_query()
    print("\n=== 3 · typed retrieval (demo beat)")
    test_typed_retrieval()
    print("\n=== 4 · refusal path")
    test_refusal()
    print("\n=== 5 · cross-document validation (§8.3)")
    test_validate()
    print("\n=== 6 · REST routes (§8, the M3<->M4 surface)")
    test_routes()
    print("\n=== 7 · MCP server (§9)")
    test_mcp(a.dump_mcp)

    if not a.live:
        # These drive the fake deliberately (simulated 429s, a poisoned rule, a fake
        # cross-encoder), so they only run offline.
        print("\n=== 8 · prompts actually sent to Claude")
        test_prompts()
        print("\n=== 9 · reranker path (fake cross-encoder — no 90MB download)")
        test_rerank()
        print("\n=== 10 · excerpt budget")
        test_excerpt_budget()
        print("\n=== 11 · claude_client retries + extract_json")
        test_client_retries()
        print("\n=== 12 · validation resilience + untyped-checklist fallback")
        test_validation_resilience()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) FAILED:")
        for f in dict.fromkeys(FAILURES):
            print(f"  - {f}")
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
