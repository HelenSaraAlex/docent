"""embed -> search -> rerank -> grounded answer. Owner: M3 (design doc §8).

Response shape is FROZEN in contract §8.2 (it drives Tab 1). Grounding guardrail:
the system prompt instructs Claude to answer ONLY from the provided units and say
"Not found in the provided document." otherwise — that is what makes the demo's
citations trustworthy. `timing_ms.degraded=true` when the cross-encoder is off or
failed to load and the pipeline fell back to cosine ordering (cut-line #3).
"""
from __future__ import annotations

import logging
import math
import re
import time

from backend.config import settings
from embeddings.base import get_provider
from llm import claude_client
from vector_store.base import Hit, get_store

log = logging.getLogger(__name__)

NOT_FOUND = "Not found in the provided document."

# Retrieval widths. top_n is the recall net the reranker then narrows to top_k.
DEFAULT_TOP_N = 30

# Excerpt budget handed to the answer model, in characters (~4 chars/token).
MAX_EXCERPT_TOKENS = 12_000
MAX_EXCERPT_CHARS = MAX_EXCERPT_TOKENS * 4

SNIPPET_CHARS = 240

ANSWER_SYSTEM = """You answer questions about a specific document using ONLY the numbered excerpts provided.

Rules:
- Use no knowledge beyond the excerpts. Do not fill gaps from general knowledge.
- If the excerpts do not contain the answer, reply exactly: "Not found in the provided document."
- Cite the excerpts you used inline as [1], [2] — every factual claim needs a citation marker.
- Prefer the exact wording of the document for rules, field names, thresholds and codes.
- If excerpts conflict, say so and cite both.
- Be concise and direct. No preamble, no "based on the provided excerpts"."""


# --------------------------------------------------------------------------- #
# timing
# --------------------------------------------------------------------------- #

class Timer:
    """t.mark("embed") records ms since the previous mark. t.result() adds "total"."""

    def __init__(self) -> None:
        self._t0 = time.perf_counter()
        self._last = self._t0
        self.marks: dict[str, float | bool] = {}

    def mark(self, name: str) -> None:
        now = time.perf_counter()
        self.marks[name] = round((now - self._last) * 1000, 1)
        self._last = now

    def result(self) -> dict:
        out = dict(self.marks)
        out["total"] = round((time.perf_counter() - self._t0) * 1000, 1)
        return out


# --------------------------------------------------------------------------- #
# filters
# --------------------------------------------------------------------------- #

def build_where(document_id: str | None = None,
                content_types: list[str] | None = None) -> dict | None:
    """Chroma `where` for 0, 1 or 2 conditions.

    Chroma errors on an empty `{}` and on `{"$and": [single]}`, so those two
    shapes must never be emitted: no filters -> None, one filter -> the bare
    condition, two -> `$and`.
    """
    conds: list[dict] = []
    if document_id:
        conds.append({"document_id": {"$eq": document_id}})
    types = [t for t in (content_types or []) if t]
    if types:
        conds.append({"content_type": {"$in": list(dict.fromkeys(types))}})
    if not conds:
        return None
    if len(conds) == 1:
        return conds[0]
    return {"$and": conds}


# --------------------------------------------------------------------------- #
# rerank
# --------------------------------------------------------------------------- #

_CE = None
_CE_FAILED = False


def _cross_encoder():
    """Module-level singleton (~90MB). Returns None if disabled or unloadable."""
    global _CE, _CE_FAILED
    if not settings.rerank_enabled or _CE_FAILED:
        return None
    if _CE is None:
        try:
            from sentence_transformers import CrossEncoder

            t0 = time.perf_counter()
            _CE = CrossEncoder(settings.reranker_model)
            log.info("[rerank] loaded %s in %.1fs",
                     settings.reranker_model, time.perf_counter() - t0)
        except Exception as e:      # noqa: BLE001 — degrade, never fail the query
            _CE_FAILED = True
            log.warning("[rerank] disabled — could not load %s: %s: %s",
                        settings.reranker_model, type(e).__name__, e)
            return None
    return _CE


def _sigmoid(x: float) -> float:
    """Cross-encoder logits -> 0..1, so `score` means the same thing on both paths."""
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def rerank(question: str, hits: list[Hit], top_k: int) -> tuple[list[Hit], bool]:
    """-> (top_k hits, degraded). Degraded means cosine order, not cross-encoder."""
    if not hits:
        return [], _cross_encoder() is None
    ce = _cross_encoder()
    if ce is None:
        return hits[:top_k], True
    try:
        scores = ce.predict([(question, h.content) for h in hits])
        scored = sorted(zip(hits, scores), key=lambda p: float(p[1]), reverse=True)
        out = []
        for h, s in scored[:top_k]:
            out.append(h.model_copy(update={"score": round(_sigmoid(float(s)), 4)}))
        return out, False
    except Exception as e:          # noqa: BLE001
        log.warning("[rerank] predict failed, falling back to cosine: %s: %s",
                    type(e).__name__, e)
        return hits[:top_k], True


# --------------------------------------------------------------------------- #
# generation
# --------------------------------------------------------------------------- #

def _meta(h: Hit, key: str, default=""):
    v = (h.metadata or {}).get(key, default)
    return default if v is None else v


def _page(h: Hit) -> int | None:
    """Chroma stores 0 for "no page" (metadata cannot hold None) — undo that here."""
    try:
        p = int(_meta(h, "page", 0) or 0)
    except (TypeError, ValueError):
        return None
    return p or None


def _excerpt_block(i: int, h: Hit) -> str:
    page = _page(h)
    head = (f"[{i}] (§ {_meta(h, 'section_path')} | {_meta(h, 'heading')} | "
            f"type: {_meta(h, 'content_type')}" + (f" | page {page}" if page else "") + ")")
    return f"{head}\n{h.content}"


def _fit_excerpts(hits: list[Hit]) -> list[Hit]:
    """Cap the payload, dropping the lowest-scoring hits first."""
    kept: list[Hit] = []
    used = 0
    for h in hits:                      # already ordered best -> worst
        cost = len(h.content) + 160
        if kept and used + cost > MAX_EXCERPT_CHARS:
            log.info("[query] excerpt budget reached, dropping %d lowest-scoring hits",
                     len(hits) - len(kept))
            break
        kept.append(h)
        used += cost
    return kept


def generate(question: str, hits: list[Hit]) -> tuple[str, dict]:
    excerpts = "\n\n".join(_excerpt_block(i, h) for i, h in enumerate(hits, 1))
    prompt = f"QUESTION: {question}\n\nEXCERPTS:\n{excerpts}"
    text, usage = claude_client.complete(prompt, system=ANSWER_SYSTEM,
                                         model=settings.answer_model, max_tokens=1024)
    return text.strip(), usage


# --------------------------------------------------------------------------- #
# assembly
# --------------------------------------------------------------------------- #

_MARKER = re.compile(r"\[(\d+)\]")


def _is_refusal(answer: str) -> bool:
    a = answer.strip().strip('"').strip().rstrip(".").strip().lower()
    return a == NOT_FOUND.rstrip(".").lower()


def _citation(h: Hit) -> dict:
    return {
        "unit_id": h.unit_id,
        "section_path": _meta(h, "section_path"),
        "heading": _meta(h, "heading"),
        "content_type": _meta(h, "content_type", "Overview"),
        "snippet": h.content[:SNIPPET_CHARS].strip(),
        "score": round(float(h.score), 4),
        "page": _page(h),
    }


def _section(h: Hit) -> dict:
    return {
        "unit_id": h.unit_id,
        "section_path": _meta(h, "section_path"),
        "heading": _meta(h, "heading"),
        "content_type": _meta(h, "content_type", "Overview"),
        "summary": _meta(h, "summary"),
        "content": h.content,
        "score": round(float(h.score), 4),
        "page": _page(h),
    }


def _select_citations(answer: str, hits: list[Hit]) -> list[Hit]:
    """Marker-driven, with the two contract exceptions in this order.

    1. A refusal always cites nothing — a refusal carrying a full citation list
       contradicts §8.2 and undercuts the trust the refusal exists to build.
    2. Otherwise, if the model emitted no markers at all, fall back to every hit.
    """
    if _is_refusal(answer):
        return []
    wanted = {int(n) for n in _MARKER.findall(answer)}
    picked = [h for i, h in enumerate(hits, 1) if i in wanted]
    return picked or list(hits)


def assemble(answer: str, hits: list[Hit], usage: dict, t: Timer,
             embedding_tokens: int, degraded: bool) -> dict:
    if _is_refusal(answer):
        answer = NOT_FOUND
    timing = t.result()
    if degraded:
        timing["degraded"] = True
    prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
    completion_tokens = int(usage.get("completion_tokens", 0) or 0)
    return {
        "answer": answer,
        "citations": [_citation(h) for h in _select_citations(answer, hits)],
        "retrieved_sections": [_section(h) for h in hits],
        "token_usage": {
            "embedding_tokens": embedding_tokens,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total": embedding_tokens + prompt_tokens + completion_tokens,
        },
        "timing_ms": timing,
    }


def empty_response(t: Timer, embedding_tokens: int = 0, degraded: bool = False) -> dict:
    timing = t.result()
    if degraded:
        timing["degraded"] = True
    return {
        "answer": NOT_FOUND,
        "citations": [],
        "retrieved_sections": [],
        "token_usage": {"embedding_tokens": embedding_tokens, "prompt_tokens": 0,
                        "completion_tokens": 0, "total": embedding_tokens},
        "timing_ms": timing,
    }


# --------------------------------------------------------------------------- #
# the pipeline
# --------------------------------------------------------------------------- #

def query(question: str, document_id: str | None = None,
          content_types: list[str] | None = None, top_k: int = 5) -> dict:
    """Contract §8.2 response. Fully instrumented — every stage lands in timing_ms."""
    question = (question or "").strip()
    top_k = max(1, min(int(top_k or 5), 20))
    t = Timer()

    embedding_tokens = max(1, len(question) // 4)
    qvec = get_provider().embed([question])[0]
    t.mark("embed")

    where = build_where(document_id, content_types)
    hits = get_store().query(qvec, top_n=DEFAULT_TOP_N, where=where)
    t.mark("search")

    hits, degraded = rerank(question, hits, top_k)
    t.mark("rerank")

    log.info("[query] document_id=%s types=%s hits=%d degraded=%s q=%r",
             document_id, content_types, len(hits), degraded, question[:80])

    if not hits:
        return empty_response(t, embedding_tokens, degraded)

    answer, usage = generate(question, _fit_excerpts(hits))
    t.mark("generate")

    return assemble(answer, hits, usage, t, embedding_tokens, degraded)
