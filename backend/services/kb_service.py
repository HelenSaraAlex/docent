"""Knowledge bases — owner: B. A KB is a *published knowledge skill*, not a new entity.

The registry already answers "what bodies of knowledge does this system know about?":
`registry/skills/<domain>/` holds one compiled knowledge skill per domain (skill_service
`publish()`). This module is the one place that turns that registry entry into the thing
retrieval actually needs — the set of `document_id`s it covers — so impact analysis can
be run against a knowledge base instead of against a single hand-picked document.

MEMBERSHIP RULE (deliberately boring, so a demo can explain it in one line):
  a KB `<domain>` contains every ingested document whose `manifest.domain` slugifies to
  `<domain>`, plus the skill's own `source_document` if that manifest still exists.

That means membership follows what was chosen at ingest time and needs no second store to
drift out of sync. Everything that could surprise a reader — a KB whose source document
was deleted, a KB that resolves to nothing, a base document that is itself a member —
comes back in `notes`, the same §5.3 convention the rest of the impact path uses.
"""
from __future__ import annotations

import logging

from backend.services import manifest_store
from registry import store

log = logging.getLogger(__name__)

KNOWLEDGE = "knowledge"


class KnowledgeBaseError(LookupError):
    """No published knowledge skill for this domain (route maps it to 404)."""


def _slug(domain: str) -> str:
    return store.slugify(domain)


def _member_documents(domain_slug: str, source_document: str) -> list[dict]:
    """Manifests in this domain, newest first, with the skill's source document folded in.

    `manifest.domain` is free text at ingest time ("Payments Policy"), while a skill
    domain is always a slug ("payments-policy"). Comparing the slugs of both is what
    makes a KB created through the UI actually match its documents.
    """
    members: list[dict] = []
    seen: set[str] = set()
    for m in manifest_store.list_all():          # already sorted newest first
        try:
            if _slug(m.domain or "") != domain_slug:
                continue
        except ValueError:                        # unusable domain string on the manifest
            continue
        seen.add(m.id)
        members.append(_row(m))

    if source_document and source_document not in seen:
        try:
            members.append(_row(manifest_store.read(source_document)))
        except FileNotFoundError:
            pass                                  # reported as a note by resolve()
    return members


def _row(m) -> dict:
    return {
        "document_id": m.id,
        "title": m.title,
        "domain": m.domain,
        "unit_count": int(m.stats.get("unit_count") or 0),
        "created_at": m.created_at,
    }


def resolve(domain: str, exclude_document_ids: list[str] | None = None) -> dict:
    """-> {domain, name, description, stale, documents, document_ids, notes}.

    Raises KnowledgeBaseError when no knowledge skill is published for `domain`.
    `exclude_document_ids` drops members from the result and says so in `notes` — impact
    analysis uses it so a newly added document is never judged against itself.
    """
    try:
        domain_slug = _slug(domain)
    except ValueError as e:
        raise KnowledgeBaseError(str(e)) from e

    try:
        entry = store.read_skill(domain_slug)
    except FileNotFoundError as e:
        raise KnowledgeBaseError(
            f"no knowledge base for domain={domain_slug!r}: publish a knowledge skill first"
        ) from e

    meta = entry["metadata"]
    if str(meta.get("type", KNOWLEDGE)).lower() != KNOWLEDGE:
        raise KnowledgeBaseError(
            f"{domain_slug!r} is a {meta.get('type')} skill, not a knowledge base")

    source_document = str(meta.get("source_document") or "")
    documents = _member_documents(domain_slug, source_document)
    notes: list[str] = []

    if source_document and not manifest_store.exists(source_document):
        notes.append(f"the knowledge skill's source document ({source_document}) is no "
                     "longer ingested and was left out of the knowledge base")

    excluded = set(exclude_document_ids or [])
    if excluded:
        kept = [d for d in documents if d["document_id"] not in excluded]
        dropped = len(documents) - len(kept)
        if dropped:
            notes.append(f"{dropped} document(s) excluded from the knowledge base because "
                         "they are the change being assessed — a document is never judged "
                         "against itself")
        documents = kept

    if not documents:
        notes.append(f"knowledge base {domain_slug!r} resolved to no ingested documents; "
                     "nothing could be retrieved as evidence")

    return {
        "domain": domain_slug,
        "name": meta.get("name") or domain_slug,
        "description": meta.get("description", ""),
        "version": meta.get("version", 1),
        "source_document": source_document,
        "documents": documents,
        "document_ids": [d["document_id"] for d in documents],
        "notes": notes,
    }


def list_kbs() -> list[dict]:
    """Every published knowledge skill, with its member documents. Powers the KB picker.

    Deliberately does NOT raise on a half-broken entry: a registry folder that cannot be
    read must not blank the dropdown mid-demo.
    """
    out: list[dict] = []
    for meta in store.list_metadata():
        if str(meta.get("type", "")).lower() != KNOWLEDGE:
            continue
        domain_slug = str(meta.get("domain") or meta.get("name") or "")
        try:
            kb = resolve(domain_slug)
        except KnowledgeBaseError as e:      # a listed skill that will not resolve
            log.warning("[kb] skipping %s: %s", domain_slug, e)
            continue
        kb["document_count"] = len(kb["document_ids"])
        kb["unit_count"] = sum(d["unit_count"] for d in kb["documents"])
        out.append(kb)
    return out


def ad_hoc(document_ids: list[str], label: str = "selected documents") -> dict:
    """A KB-shaped wrapper around explicit document ids.

    Keeps the impact path single-shaped: a caller that still passes one
    `target_document_id` (the pre-KB API, and the MCP tool's old argument) becomes a
    one-document knowledge base rather than a second code path through the service.
    """
    documents, notes = [], []
    for doc_id in dict.fromkeys(document_ids or []):
        try:
            documents.append(_row(manifest_store.read(doc_id)))
        except FileNotFoundError:
            notes.append(f"document {doc_id} is not ingested and was skipped")
    if not documents:
        notes.append("no ingested documents were selected; nothing could be retrieved "
                     "as evidence")
    return {
        "domain": "",
        "name": documents[0]["title"] if len(documents) == 1 else label,
        "description": "",
        "version": 0,
        "source_document": "",
        "documents": documents,
        "document_ids": [d["document_id"] for d in documents],
        "notes": notes,
    }
