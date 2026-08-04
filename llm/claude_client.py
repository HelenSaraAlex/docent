"""THE ONLY place that calls Anthropic — owner: M3. STUB (stub by 09:30 D1, real by 11:00).

Centralizes model ids, retries and token accounting (contract §6). Every Claude
call in the system routes through complete(); that is how the demo's token-usage
chip works.
"""
from __future__ import annotations
from typing import Any


def complete(prompt: str, system: str = "", model: str | None = None,
             max_tokens: int = 4096, json_mode: bool = False) -> tuple[str, dict]:
    """Returns (text, usage) where usage = {prompt_tokens, completion_tokens, total}.

    Retries 3x on 429/5xx with backoff.
    """
    raise NotImplementedError("M3: llm/claude_client.complete")


def extract_json(text: str) -> Any:
    """Strip markdown fences, find the outermost [...] or {...}, json.loads.

    Raises ValueError. M2's enricher and M3's validator BOTH use this —
    do not reimplement it locally.
    """
    raise NotImplementedError("M3: llm/claude_client.extract_json")


def merge_usage(*usages: dict) -> dict:
    """Sum prompt_tokens / completion_tokens / total across calls.

    Every service that makes multiple LLM calls returns merge_usage(...) as its
    token_usage.
    """
    raise NotImplementedError("M3: llm/claude_client.merge_usage")
