"""Stage 4b: batched Claude enrichment. Owner: M2.

Fills `content_type` / `summary` / `keywords` on each unit, in place.

Four properties matter more than the prompt:

1. **Cache-first**, keyed on `content_hash` — makes re-ingest cheap (design doc
   §17) and, more usefully today, makes your tenth debugging run of the same PDF
   instant and free.
2. **Batched** — one Claude call per `ENRICH_BATCH_SIZE` units, with an `idx` echo
   so the response is mappable even if the model reorders.
3. **Concurrent** — 4 workers. A 150-unit doc is 10 batches; serial at ~4s each is
   40s of on-stage silence, concurrent is ~12s.
4. **Never raises** (contract §6). A failed batch degrades its units to Overview
   with an empty summary and logs. On stage a doc with 90% typed units is fine;
   a 500 is not.
"""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

from backend.config import settings
from backend.models.core import ContentType, SemanticUnit
from llm.claude_client import complete, extract_json
from parser.segmenter import heuristic_type      # FROZEN import path (contract §6)

log = logging.getLogger(__name__)

MAX_WORKERS = 4
MAX_UNIT_CHARS = 1200       # we are classifying, not reading; drop to 1000 if enrichment is slow
MAX_KEYWORDS = 6

SYSTEM = "You classify and summarize units of a technical/regulatory document."

PROMPT_HEADER = """You classify and summarize units of a technical/regulatory document.

For EACH numbered unit below return an object:
{"idx": <int>,
 "content_type": one of ["Definition","Procedure","ValidationRule","Warning","Example",
                         "Specification","FAQ","Exception","Overview"],
 "summary": "1-2 sentence factual summary, no preamble",
 "keywords": [3-6 short lowercase domain terms]}

Classification guidance:
- ValidationRule: states a requirement/constraint ("must", "shall", "is required to")
- Exception: carves out a case where a rule does not apply
- Definition: defines a term
- Procedure: ordered steps to accomplish something
- Specification: structural/format detail, field tables, message layouts
- Warning: cautions about consequences or common errors
- Example: a concrete instance or sample
- FAQ: question-and-answer form
- Overview: descriptive/introductory context (fallback only)

Return ONLY a JSON array of these objects, one per unit, same order.

UNITS:
"""

_VALID_TYPES = {ct.value: ct for ct in ContentType}


# --------------------------------------------------------------------------- #
# cache
# --------------------------------------------------------------------------- #

def _cache_path(content_hash: str):
    return settings.enrich_cache_dir / f"{content_hash}.json"


def _cache_get(content_hash: str) -> dict | None:
    if not content_hash:
        return None
    p = _cache_path(content_hash)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:      # noqa: BLE001 — a corrupt cache entry is a miss, not a failure
        log.warning("[enrich] bad cache entry %s: %s", p.name, e)
        return None


def _cache_put(content_hash: str, payload: dict) -> None:
    if not content_hash:
        return
    try:
        settings.enrich_cache_dir.mkdir(parents=True, exist_ok=True)
        _cache_path(content_hash).write_text(json.dumps(payload), encoding="utf-8")
    except Exception as e:      # noqa: BLE001 — never fail an ingest over a cache write
        log.warning("[enrich] cache write failed for %s: %s", content_hash, e)


# --------------------------------------------------------------------------- #
# per-unit application
# --------------------------------------------------------------------------- #

def _payload(u: SemanticUnit, raw: dict) -> dict:
    """Normalize one model response object into a cacheable payload."""
    ct = raw.get("content_type")
    if ct not in _VALID_TYPES:
        if ct:
            log.debug("[enrich] unknown content_type %r -> Overview", ct)
        ct = ContentType.OVERVIEW.value
    kws = raw.get("keywords") or []
    if isinstance(kws, str):
        kws = [k.strip() for k in kws.split(",")]
    keywords = [str(k).strip().lower() for k in kws if str(k).strip()][:MAX_KEYWORDS]
    return {
        "content_type": ct,
        "summary": str(raw.get("summary") or "").strip(),
        "keywords": keywords,
    }


def _apply(u: SemanticUnit, payload: dict) -> None:
    u.content_type = _VALID_TYPES.get(payload.get("content_type", ""), ContentType.OVERVIEW)
    u.summary = payload.get("summary", "") or ""
    u.keywords = list(payload.get("keywords") or [])


def _unit_block(idx: int, u: SemanticUnit) -> str:
    body = (u.content or "")[:MAX_UNIT_CHARS]
    return f"[{idx}] (section: {u.section_path} | heading: {u.heading})\n{body}\n"


# --------------------------------------------------------------------------- #
# one batch
# --------------------------------------------------------------------------- #

def _enrich_batch(batch: list[SemanticUnit]) -> int:
    """Enrich one batch in place. Returns how many units got a real classification.

    Swallows every exception: the caller must never see one.
    """
    if not batch:
        return 0
    prompt = PROMPT_HEADER + "\n".join(_unit_block(i + 1, u) for i, u in enumerate(batch))
    try:
        text, _usage = complete(prompt, system=SYSTEM, model=settings.enrich_model,
                                max_tokens=4096, json_mode=True)
        data = extract_json(text)
        if isinstance(data, dict):
            # A single object, or {"units": [...]} — accept both.
            data = data.get("units") or data.get("results") or [data]
        if not isinstance(data, list):
            raise ValueError(f"expected a JSON array, got {type(data).__name__}")
    except Exception as e:      # noqa: BLE001 — degrade, never raise (contract §6)
        log.warning("[enrich] batch of %d failed, leaving units untyped: %s: %s",
                    len(batch), type(e).__name__, e)
        return 0

    # Map by the echoed 1-based idx; fall back to positional order when absent.
    by_idx: dict[int, dict] = {}
    positional: list[dict] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            by_idx[int(item["idx"])] = item
        except (KeyError, TypeError, ValueError):
            positional.append(item)

    applied = 0
    for i, u in enumerate(batch):
        raw = by_idx.get(i + 1)
        if raw is None:
            # positional fallback, in order, for items that omitted idx
            raw = positional.pop(0) if positional else None
        if raw is None:
            continue            # array shorter than the batch: leave the rest unenriched
        payload = _payload(u, raw)
        _apply(u, payload)
        _cache_put(u.content_hash, payload)
        applied += 1
    if applied < len(batch):
        log.warning("[enrich] batch returned %d/%d usable items", applied, len(batch))
    return applied


# --------------------------------------------------------------------------- #
# public entry point
# --------------------------------------------------------------------------- #

def enrich_units(units: list[SemanticUnit],
                 on_progress: Callable[[float], None] | None = None) -> list[SemanticUnit]:
    """Fill content_type/summary/keywords in place. NEVER raises.

    `on_progress` is optional and additive to the frozen contract §6 signature:
    it receives a 0.0-1.0 fraction after each batch so `ingestion_service` can move
    the progress bar through the 0.40-0.75 band instead of freezing at 0.40.
    """
    units = list(units)
    if not units:
        return units

    settings.enrich_cache_dir.mkdir(parents=True, exist_ok=True)

    # ---- cut-line #4: no LLM at all ----
    if not settings.enrich_enabled:
        for u in units:
            u.content_type = heuristic_type(u.content, u.block_kind)
            u.summary = ""
        log.info("[enrich] ENRICH_ENABLED=false — heuristic classified %d units", len(units))
        if on_progress:
            _safe_progress(on_progress, 1.0)
        return units

    # ---- cache first, before any API call ----
    misses: list[SemanticUnit] = []
    hits = 0
    for u in units:
        cached = _cache_get(u.content_hash)
        if cached:
            _apply(u, cached)
            hits += 1
        else:
            misses.append(u)
    log.info("[enrich] %d units: %d cache hits, %d to classify", len(units), hits, len(misses))

    if not misses:
        if on_progress:
            _safe_progress(on_progress, 1.0)
        return units

    size = max(1, int(settings.enrich_batch_size))
    batches = [misses[i:i + size] for i in range(0, len(misses), size)]
    done = 0
    try:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            for _applied in pool.map(_enrich_batch, batches):
                done += 1
                if on_progress:
                    _safe_progress(on_progress, done / len(batches))
    except Exception as e:      # noqa: BLE001 — even a pool failure must not raise
        log.error("[enrich] pool failure after %d/%d batches: %s: %s",
                  done, len(batches), type(e).__name__, e)

    untyped = sum(1 for u in units if u.content_type is ContentType.OVERVIEW and not u.summary)
    log.info("[enrich] done: %d batches, %d units still untyped", len(batches), untyped)
    return units


def _safe_progress(cb: Callable[[float], None], frac: float) -> None:
    try:
        cb(max(0.0, min(1.0, frac)))
    except Exception as e:      # noqa: BLE001 — a progress callback must never break enrichment
        log.warning("[enrich] on_progress raised: %s", e)


def cache_stats() -> dict:
    """Debugging aid for the demo: how much enrichment is already paid for."""
    d = settings.enrich_cache_dir
    n = len(list(d.glob("*.json"))) if d.exists() else 0
    return {"cached_units": n, "path": str(d)}
