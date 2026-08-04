"""Registry search — owner: M1 (Day 2). STUB.

Keyword first (name/description/tags/domain, scored by match count). Optional
embedding search is cut-line #2 — drop to keyword-only if behind.
"""
from __future__ import annotations


def search(q: str, top_k: int = 10) -> list[dict]:
    """-> metadata dicts each with an extra "score" """
    raise NotImplementedError("M1: registry/search.search")
