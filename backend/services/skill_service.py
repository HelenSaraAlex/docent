"""SKILL.md generation + publishing — owner: M1 (Day 2).

Shapes frozen in contract §8.4. publish() ALWAYS overwrites type ("knowledge"),
domain, source_document, source_checksum (read from the manifest), created_at and
version; the client supplies only {name, description, tags} (+ concept_count, which the
generator computed and M4 passes straight back).

Thin by design: `manifest_store.read` -> `generate_skill_md` -> `store.write_skill`.
Nothing here knows about HTTP or MCP.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from backend.models.core import iter_units
from backend.services import manifest_store
from registry import store
from skill_generator.generator import generate_skill_md

log = logging.getLogger(__name__)

CLIENT_FIELDS = ("name", "description", "tags", "concept_count")


def generate(document_id: str, domain: str) -> dict:
    """-> {skill_md, domain, stats: {unit_count, section_count, token_usage, concept_count}}"""
    manifest = manifest_store.read(document_id)         # FileNotFoundError -> 404
    domain_slug = store.slugify(domain or manifest.domain or manifest.id)
    version = _next_version(domain_slug)

    skill_md, gen_stats = generate_skill_md(manifest, domain_slug, version=version)

    stats = {
        "unit_count": len(iter_units(manifest)),
        "section_count": _count_sections(manifest.sections),
        "token_usage": gen_stats.get("token_usage", {}),
        "concept_count": gen_stats.get("concept_count", 0),
    }
    if gen_stats.get("degraded"):
        # Same convention as §8.3's `notes`: human-readable strings M4 shows as a banner.
        stats["notes"] = gen_stats["degraded"]
    log.info("[skill] generated domain=%s document_id=%s units=%d concepts=%d",
             domain_slug, document_id, stats["unit_count"], stats["concept_count"])
    return {"skill_md": skill_md, "domain": domain_slug, "stats": stats}


def publish(document_id: str, domain: str, skill_md: str, metadata: dict) -> dict:
    """-> {path, metadata}. The service owns every field except name/description/tags."""
    if not (skill_md or "").strip():
        raise ValueError("skill_md is empty — generate before publishing")
    manifest = manifest_store.read(document_id)         # FileNotFoundError -> 404
    domain_slug = store.slugify(domain or manifest.domain or manifest.id)

    client = {k: v for k, v in (metadata or {}).items() if k in CLIENT_FIELDS}
    meta = {
        "name": client.get("name") or domain_slug,
        "description": client.get("description") or f"Domain knowledge for {domain_slug}.",
        "tags": _tags(client.get("tags")),
        "concept_count": int(client.get("concept_count") or 0),
        # --- always overwritten, never taken from the client (contract §8.4) ---
        "type": "knowledge",
        "domain": domain_slug,
        "source_document": document_id,
        "source_checksum": manifest.checksum,
        "created_at": _utcnow(),
        "version": 1,                       # store bumps this if the folder already exists
    }
    path = store.write_skill(domain_slug, skill_md, meta)
    # `stale` is computed, never stored — but M4's publish fixture carries it, so the
    # response shape matches the registry rows they render. Freshly published = not stale.
    return {"path": path, "metadata": dict(meta, stale=False)}


# --------------------------------------------------------------------------- #
def _next_version(domain: str) -> int:
    """Preview the version publish() will write, so the frontmatter doesn't lie."""
    try:
        return int(store.read_skill(domain)["metadata"].get("version", 1)) + 1
    except (FileNotFoundError, ValueError, TypeError):
        return 1


def _tags(raw: object) -> list[str]:
    if isinstance(raw, str):
        raw = [t for t in raw.replace(",", " ").split() if t]
    if not isinstance(raw, (list, tuple)):
        return []
    return [str(t).strip() for t in raw if str(t).strip()][:12]


def _count_sections(sections: list) -> int:
    return sum(1 + _count_sections(s.children) for s in sections)


def _utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
