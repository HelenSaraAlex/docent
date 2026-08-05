"""Skill registry read path — owner: M1 (Day 2) / Member A (phase 2).

`stale` is computed at read time: metadata.source_checksum != manifest.checksum
(False if the manifest is gone). Nothing is cached — the badge has to flip the moment M2
re-ingests a changed document, which is exactly the demo beat.

Capability skills have no source document, so they are never stale.

Phase 2 adds audience scoping. `visible_to()` is the ONE rule three surfaces share —
REST (`?audience=`), the MCP tool list (`SKE_ROLE`) and the UI role selector. Import it;
never reimplement it, or the three surfaces will disagree about who can see what and the
disagreement will surface on stage.
"""
from __future__ import annotations

import logging

from backend.services import manifest_store
from registry import search as registry_search
from registry import store

log = logging.getLogger(__name__)

ALL = "all"


def visible_to(meta: dict, audience: str | None) -> bool:
    """True if this skill should be shown to `audience`. None/"all" sees everything."""
    role = (audience or "").strip().lower()
    if not role or role == ALL:
        return True
    tags = [str(a).strip().lower() for a in (meta.get("audience") or [ALL])]
    return ALL in tags or role in tags


def list_skills(audience: str | None = None, type: str | None = None) -> list[dict]:
    """Every published skill, filtered by audience and/or type."""
    kind = (type or "").strip().lower() or None
    out = [_decorate(m) for m in store.list_metadata()]
    if kind:
        out = [m for m in out if str(m.get("type", "")).lower() == kind]
    return [m for m in out if visible_to(m, audience)]


def search(q: str, top_k: int = 10, audience: str | None = None) -> list[dict]:
    """Keyword search over the skills this audience can see (contract §8.1 + `score`)."""
    return registry_search.search(q, top_k=top_k, candidates=list_skills(audience=audience))


def load_skill(domain: str) -> dict:
    """-> {skill_md, metadata}. Raises FileNotFoundError if the skill is not published."""
    entry = store.read_skill(domain)
    return {"skill_md": entry["skill_md"], "metadata": _decorate(entry["metadata"])}


# --------------------------------------------------------------------------- #
def _decorate(meta: dict) -> dict:
    out = dict(meta)
    out["stale"] = _is_stale(meta)
    out.setdefault("audience", [ALL])
    out.setdefault("updated_at", meta.get("created_at", ""))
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
