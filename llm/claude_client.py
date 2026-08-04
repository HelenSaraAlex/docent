"""THE ONLY place that calls Anthropic. Owner: M3 (contract §6).

Centralizes model ids, retries and token accounting. Every Claude call in the
system routes through `complete()` — that is how the demo's token-usage chip works.

Implemented here as the minimum M2's enricher needs; M3 owns this file and should
extend it (streaming, tool-use for strict JSON, per-request budget caps) rather
than adding a second Anthropic call site anywhere else.
"""
from __future__ import annotations

import json
import logging
import re
import time
from functools import lru_cache
from typing import Any

from backend.config import settings

log = logging.getLogger(__name__)

MAX_RETRIES = 3
BACKOFF_BASE_S = 1.5

_JSON_INSTRUCTION = (
    "Respond with valid JSON only. No prose, no explanation, no markdown code fences."
)

# Process-wide accounting. Handy for "how much did that ingest cost?" on stage.
TOTALS: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0, "total": 0, "calls": 0}


class LLMError(RuntimeError):
    """Raised after retries are exhausted, or when no API key is configured."""


@lru_cache(maxsize=1)
def _client():
    if not settings.anthropic_api_key:
        raise LLMError("ANTHROPIC_API_KEY is not set — copy .env.example to .env and fill it in")
    import anthropic

    return anthropic.Anthropic(api_key=settings.anthropic_api_key)


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if isinstance(status, int):
        return status == 429 or 500 <= status < 600
    # Connection/timeout errors carry no status but are worth one more try.
    return isinstance(exc, (TimeoutError, ConnectionError))


def complete(prompt: str, system: str = "", model: str | None = None,
             max_tokens: int = 4096, json_mode: bool = False) -> tuple[str, dict]:
    """Returns (text, usage) where usage = {prompt_tokens, completion_tokens, total}.

    Retries 3x on 429/5xx with exponential backoff. `json_mode=True` appends a
    JSON-only instruction to the system prompt (the Messages API has no native
    JSON mode); pair it with `extract_json()` on the way out.
    """
    mdl = model or settings.answer_model
    sys_prompt = f"{system}\n\n{_JSON_INSTRUCTION}".strip() if json_mode else system

    last: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        t0 = time.perf_counter()
        try:
            resp = _client().messages.create(
                model=mdl,
                max_tokens=max_tokens,
                system=sys_prompt or None,
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(getattr(b, "text", "") for b in resp.content)
            u = getattr(resp, "usage", None)
            usage = {
                "prompt_tokens": int(getattr(u, "input_tokens", 0) or 0),
                "completion_tokens": int(getattr(u, "output_tokens", 0) or 0),
            }
            usage["total"] = usage["prompt_tokens"] + usage["completion_tokens"]
            for k, v in usage.items():
                TOTALS[k] += v
            TOTALS["calls"] += 1
            # Log latency next to the token counts: on a slow demo this one line
            # tells you instantly whether it's the LLM or your own code.
            log.info("[llm] model=%s prompt_tokens=%d completion_tokens=%d latency_ms=%d "
                     "(attempt %d)", mdl, usage["prompt_tokens"], usage["completion_tokens"],
                     int((time.perf_counter() - t0) * 1000), attempt)
            return text, usage
        except LLMError:
            raise                                   # no key — retrying cannot help
        except Exception as e:                      # noqa: BLE001
            last = e
            if attempt == MAX_RETRIES or not _is_retryable(e):
                break
            sleep = BACKOFF_BASE_S ** attempt
            log.warning("[llm] %s: %s — retry %d/%d in %.1fs",
                        type(e).__name__, e, attempt, MAX_RETRIES, sleep)
            time.sleep(sleep)
    raise LLMError(f"Claude call failed after {MAX_RETRIES} attempts: {type(last).__name__}: {last}")


_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


def extract_json(text: str) -> Any:
    """Strip markdown fences, find the outermost [...] or {...}, json.loads.

    Raises ValueError. M2's enricher and M3's validator BOTH use this —
    do not reimplement it locally.
    """
    if not text or not text.strip():
        raise ValueError("empty response, no JSON to extract")
    s = _FENCE.sub("", text.strip())
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    # Fall back to the outermost bracketed span; prefer whichever opens first.
    candidates = [(s.find(o), o, c) for o, c in (("[", "]"), ("{", "}")) if s.find(o) != -1]
    for start, _open, close in sorted(candidates):
        end = s.rfind(close)
        if end > start:
            try:
                return json.loads(s[start:end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"no parseable JSON in response: {text[:200]!r}")


def merge_usage(*usages: dict) -> dict:
    """Sum prompt_tokens / completion_tokens / total across calls.

    Every service that makes multiple LLM calls returns merge_usage(...) as its
    token_usage. Extra keys (e.g. embedding_tokens) are summed too, so a caller
    can fold in non-LLM counters.
    """
    out: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0, "total": 0}
    for u in usages:
        for k, v in (u or {}).items():
            if isinstance(v, (int, float)):
                out[k] = out.get(k, 0) + int(v)
    return out
