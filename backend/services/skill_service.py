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

CLIENT_FIELDS = ("name", "description", "tags", "concept_count", "audience")

# Phase 2 (10_INT_2.MD §5.1/§6). "all" wins alone: a skill visible to everyone must not
# also carry a role, or filtering becomes ambiguous.
AUDIENCES = ("all", "developer", "product", "compliance")
CAPABILITY_FIELDS = ("requires_tools", "operates_on")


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
    now = _utcnow()
    # Republishing must not silently reset what the client did not send. `created_at`
    # is first-write forever (contract §5.1) and `audience` is the field the whole
    # role-scoping story rests on (§6) — a regenerate-after-the-source-changed would
    # otherwise un-scope the skill back to ["all"] and quietly break demo beat 4.
    prev = _existing(domain_slug) or {}
    # Presence, not truthiness: a key the client SENT wins even when it is empty (that
    # is how you clear tags), a key the client OMITTED falls back to what is already
    # published (that is how a regenerate keeps its audience). `or` on its own would
    # make "" and [] indistinguishable from "not sent" and silently resurrect old values.
    def carried(key: str, fallback):
        return client[key] if key in client and client[key] is not None else fallback

    audience = carried("audience", prev.get("audience"))
    meta = {
        "name": carried("name", prev.get("name")) or domain_slug,
        "description": (carried("description", prev.get("description"))
                        or f"Domain knowledge for {domain_slug}."),
        "tags": _tags(carried("tags", prev.get("tags"))),
        "audience": normalise_audience(audience),
        "concept_count": int(client.get("concept_count") or 0),
        # --- always overwritten, never taken from the client (contract §8.4) ---
        "type": "knowledge",
        "domain": domain_slug,
        "source_document": document_id,
        "source_checksum": manifest.checksum,
        "created_at": prev.get("created_at") or now,
        "updated_at": now,
        "version": 1,                       # store bumps this if the folder already exists
    }
    path = store.write_skill(domain_slug, skill_md, meta)
    # `stale` is computed, never stored — but M4's publish fixture carries it, so the
    # response shape matches the registry rows they render. Freshly published = not stale.
    return {"path": path, "metadata": dict(meta, stale=False)}


# --------------------------------------------------------------------------- #
# phase 2 — the single write path behind POST, PUT and the MCP write tools
# --------------------------------------------------------------------------- #
def create_or_update(domain: str, body: dict, *, allow_create: bool) -> dict:
    """-> {path, metadata}. One code path, so create and edit cannot drift apart.

    Client-supplied keys: name, description, tags, audience, skill_md, requires_tools,
    operates_on. Always service-owned: type, domain, created_at, updated_at, version and
    — for knowledge skills — source_document / source_checksum, re-read from the manifest
    and never taken from the client (the §8.4 precedence rule, extended).

    Raises ValueError (-> 400/409) and FileNotFoundError (-> 404); the route maps them.
    """
    body = dict(body or {})
    domain_slug = store.slugify(domain)
    existing = _existing(domain_slug)

    if allow_create and existing:
        raise ValueError(f"exists: a skill is already published for domain {domain_slug!r}")
    if not allow_create and not existing:
        raise FileNotFoundError(f"no published skill for domain {domain_slug!r}")

    kind = str((existing or {}).get("type") or body.get("type") or "capability").lower()
    if kind not in ("capability", "knowledge"):
        raise ValueError(f"type must be 'capability' or 'knowledge', got {kind!r}")
    if allow_create and kind == "knowledge":
        # A hand-created "knowledge" skill has no source document, so it can never go
        # stale and can never be regenerated — it would look like a compiled skill and
        # behave like a stray text file. Compile it instead.
        raise ValueError("knowledge skills are compiled, not authored: use "
                         "POST /api/skills/generate then /api/skills/publish")

    skill_md = body.get("skill_md")
    if kind == "knowledge" and (skill_md or "").strip():
        # A generated skill whose markdown is hand-edited silently stops matching its
        # source document, and the stale badge can no longer tell the truth.
        raise ValueError("regenerate instead of hand-editing a generated skill: "
                         "skill_md is read-only for type 'knowledge'")
    if kind == "capability" and allow_create and not (skill_md or "").strip():
        raise ValueError("skill_md is required when creating a capability skill")

    patch: dict = {}
    if body.get("name"):
        patch["name"] = str(body["name"]).strip()
    if body.get("description") is not None:
        patch["description"] = str(body["description"]).strip()
    if body.get("tags") is not None:
        patch["tags"] = _tags(body["tags"])
    if body.get("audience") is not None:
        patch["audience"] = normalise_audience(body["audience"])
    for field in CAPABILITY_FIELDS:
        if body.get(field) is not None:
            patch[field] = [str(x).strip() for x in body[field] if str(x).strip()]
    patch["updated_at"] = _utcnow()
    patch["type"] = kind
    patch["domain"] = domain_slug

    if existing:
        path, meta = store.update_skill(domain_slug, skill_md, patch)
        log.info("[skill] updated %s -> v%s", domain_slug, meta.get("version"))
        return {"path": path, "metadata": dict(meta, stale=_stale(meta))}

    meta = {
        "name": patch.get("name") or domain_slug,
        "description": patch.get("description") or f"Capability skill {domain_slug}.",
        "tags": patch.get("tags", []),
        "audience": patch.get("audience", ["all"]),
        "concept_count": int(body.get("concept_count") or 0),
        "type": kind,
        "domain": domain_slug,
        # Authored skills have no source document, so they are never stale (§8.4).
        "source_document": "",
        "source_checksum": "",
        "created_at": patch["updated_at"],
        "updated_at": patch["updated_at"],
        "version": 1,
    }
    for field in CAPABILITY_FIELDS:
        meta[field] = patch.get(field, [])
    path = store.write_skill(domain_slug, skill_md or "", meta)
    log.info("[skill] created %s (%s)", domain_slug, kind)
    return {"path": path, "metadata": dict(meta, stale=False)}


def delete(domain: str) -> dict:
    """-> {domain, type, deleted: True}. Raises FileNotFoundError if nothing was there.

    Registry-only by design: the source document and its vectors are untouched, so a
    deleted knowledge skill is one Generate click away from coming back.
    """
    domain_slug = store.slugify(domain)
    kind = store.delete_skill(domain_slug)
    if kind is None:
        raise FileNotFoundError(f"no published skill for domain {domain_slug!r}")
    return {"domain": domain_slug, "type": kind, "deleted": True}


def normalise_audience(raw: object) -> list[str]:
    """-> a clean audience list. Unknown values are dropped; "all" collapses the list."""
    if isinstance(raw, str):
        raw = [t for t in raw.replace(",", " ").split() if t]
    if not isinstance(raw, (list, tuple)) or not raw:
        return ["all"]
    picked = [str(a).strip().lower() for a in raw if str(a).strip()]
    known = [a for a in dict.fromkeys(picked) if a in AUDIENCES]
    if not known or "all" in known:
        return ["all"]
    return known


def _existing(domain_slug: str) -> dict | None:
    try:
        return store.read_skill(domain_slug)["metadata"]
    except (FileNotFoundError, ValueError):
        return None


def _stale(meta: dict) -> bool:
    source, checksum = meta.get("source_document"), meta.get("source_checksum")
    if not source or not checksum:
        return False
    try:
        return manifest_store.read(source).checksum != checksum
    except Exception:       # noqa: BLE001 — a missing manifest reads as "not stale" (§8.4)
        return False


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
