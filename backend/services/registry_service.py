"""Skill registry read path — owner: M1 (Day 2).

`stale` is computed at read time: metadata.source_checksum != manifest.checksum
(False if the manifest is gone). Nothing is cached — the badge has to flip the moment M2
re-ingests a changed document, which is exactly the demo beat.

Capability skills have no source document, so they are never stale.
"""
from __future__ import annotations

import logging

from backend.services import manifest_store
from registry import search as registry_search
from registry import store

log = logging.getLogger(__name__)


def list_skills() -> list[dict]:
    return [_decorate(m) for m in store.list_metadata()]


def search(q: str, top_k: int = 10) -> list[dict]:
    return registry_search.search(q, top_k=top_k, candidates=list_skills())


def load_skill(domain: str) -> dict:
    """-> {skill_md, metadata}. Raises FileNotFoundError if the skill is not published."""
    entry = store.read_skill(domain)
    return {"skill_md": entry["skill_md"], "metadata": _decorate(entry["metadata"])}


# --------------------------------------------------------------------------- #
def _decorate(meta: dict) -> dict:
    out = dict(meta)
    out["stale"] = _is_stale(meta)
    return out


def _is_stale(meta: dict) -> bool:
    source = meta.get("source_document")
    checksum = meta.get("source_checksum")
    if not source or not checksum:
        return False                    # capability skill, or hand-dropped without a source
    try:
        return manifest_store.read(source).checksum != checksum
    except FileNotFoundError:
        return False                    # source deleted: "unknown", not "stale" (contract §8.4)
    except Exception as e:              # noqa: BLE001 — a bad manifest must not break the grid
        log.warning("[registry] stale check failed for %s: %s", meta.get("name"), e)
        return False
