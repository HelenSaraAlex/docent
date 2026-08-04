"""Registry search — owner: M1 (Day 2).

Keyword scoring, per the M1 plan: 3x name match + 2x tag match + 1x description/domain
match, case-insensitive substring, per query term. Semantic search over the description
(`embeddings.get_provider()`) is **cut-line #2** — deliberately not built: nothing new
ships after the D2 15:00 freeze, and keyword search over a 5-row registry is
indistinguishable on stage.

`search()` here scores whatever metadata list it is handed, so `registry_service` can
decorate with `stale` first and keep this module filesystem-free.
"""
from __future__ import annotations

import re

from registry import store

W_NAME = 3
W_TAG = 2
W_TEXT = 1
_TERM_RE = re.compile(r"[a-z0-9]+")


def search(q: str, top_k: int = 10, candidates: list[dict] | None = None) -> list[dict]:
    """-> metadata dicts each with an extra "score" (contract §8.1), best first."""
    items = candidates if candidates is not None else store.list_metadata()
    terms = _TERM_RE.findall((q or "").lower())
    if not terms:
        # An empty query is "browse", not "no results" — Tab 3 opens with an empty box.
        return [dict(m, score=0) for m in items][:top_k]

    scored: list[dict] = []
    for m in items:
        score = score_one(m, terms)
        if score:
            scored.append(dict(m, score=score))
    scored.sort(key=lambda m: (-m["score"], str(m.get("name", ""))))
    return scored[:top_k]


def score_one(meta: dict, terms: list[str]) -> int:
    name = str(meta.get("name", "")).lower()
    domain = str(meta.get("domain", "")).lower()
    description = str(meta.get("description", "")).lower()
    tags = " ".join(str(t) for t in (meta.get("tags") or [])).lower()
    total = 0
    for t in terms:
        if t in name:
            total += W_NAME
        if t in tags:
            total += W_TAG
        if t in description or t in domain:
            total += W_TEXT
    return total
