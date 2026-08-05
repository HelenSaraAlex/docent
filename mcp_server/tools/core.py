"""The six phase-1 MCP tools — moved here VERBATIM from server.py in the phase-2
integration commit (10_INT_2.MD §3.1). Owner: frozen. Do not reword a description:
that text is the agent's documentation and it was tuned in phase 1.

Every tool module in this package exposes the same two things:
  TOOLS: dict[str, dict]              # static tools: {description, schema, handler}
  dynamic_tools() -> dict[str, dict]  # OPTIONAL: tools computed at list time
`mcp_server/server.py` merges them and owns the transport. Nothing here touches stdout.
"""
from __future__ import annotations

import logging

from backend.services import ingestion_service, manifest_store, query_service, validation_service

log = logging.getLogger("mcp_server.tools.core")

# Import guard (phase-1 M3 doc P3): M1's registry/skill modules are optional. If they
# are broken, the server still starts and the other four tools still work.
try:
    from backend.services import registry_service, skill_service

    _M1_READY = True
except Exception as e:      # noqa: BLE001
    registry_service = skill_service = None     # type: ignore[assignment]
    _M1_READY = False
    log.warning("skill/registry tools not registered: %s: %s", type(e).__name__, e)


def compress_document(document_id: str) -> dict:
    """Manifest -> agent-sized outline. Deliberately NOT the whole manifest:
    dumping a 148-unit tree into an agent's context is the opposite of compression.
    """
    m = manifest_store.read(document_id)
    sections: list[dict] = []

    def walk(s) -> None:
        sections.append({"path": s.path, "heading": s.heading, "unit_count": len(s.units)})
        for c in s.children:
            walk(c)

    for s in m.sections:
        walk(s)

    stats = m.stats or {}
    return {
        "document_id": m.id,
        "title": m.title,
        "domain": m.domain,
        "section_count": int(stats.get("section_count") or len(sections)),
        "unit_count": int(stats.get("unit_count") or sum(x["unit_count"] for x in sections)),
        "type_counts": dict(stats.get("type_counts") or {}),
        "sections": sections,
        "relationships": [r.model_dump() for r in m.relationships],
        "status": ingestion_service.get_status(m.id).get("stage", "unknown"),
    }


# --------------------------------------------------------------------------- #
# tool registry: schema + handler, side by side
# --------------------------------------------------------------------------- #

def _str(desc: str) -> dict:
    return {"type": "string", "description": desc}


TOOLS: dict[str, dict] = {
    "query_document": {
        "description": (
            "Ask a natural-language question about an ingested document and get a grounded, "
            "cited answer. Retrieval is typed and reranked; the answer uses ONLY text from the "
            "document and returns 'Not found in the provided document.' when the document does "
            "not cover the question. Returns the answer, the citations behind it, and every "
            "retrieved excerpt so you can verify the reasoning yourself."),
        "schema": {
            "type": "object",
            "properties": {
                "question": _str("The question to answer, in natural language."),
                "document_id": _str(
                    "Restrict retrieval to this document id. Omit to search every ingested "
                    "document — usually you want to pass it."),
                "content_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": [
                        "Definition", "Procedure", "ValidationRule", "Warning", "Example",
                        "Specification", "FAQ", "Exception", "Overview"]},
                    "description": (
                        "Only retrieve units of these semantic types. Use "
                        "[\"ValidationRule\",\"Exception\"] for 'what are the rules', "
                        "[\"Procedure\"] for 'how do I', [\"Definition\"] for 'what is'."),
                },
                "top_k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5,
                          "description": "How many excerpts to ground the answer in (default 5)."},
            },
            "required": ["question"],
        },
        "handler": lambda a: query_service.query(
            a["question"], a.get("document_id"), a.get("content_types"), int(a.get("top_k") or 5)),
    },
    "compress_document": {
        "description": (
            "Get a compact structural summary of an ingested document: title, domain, section "
            "outline with per-section unit counts, and a breakdown of how many units of each "
            "semantic type it contains. Call this FIRST when you meet an unfamiliar document — "
            "it is a few hundred tokens instead of the full text, and it tells you which "
            "sections and content types are worth querying."),
        "schema": {
            "type": "object",
            "properties": {"document_id": _str("The document id to summarize.")},
            "required": ["document_id"],
        },
        "handler": lambda a: compress_document(a["document_id"]),
    },
    "validate_document": {
        "description": (
            "Cross-document compliance check. Reads the rules out of one document (the "
            "checklist) and judges a second document (the policy) against each one, retrieving "
            "the policy's own wording as evidence. Every row comes back as compliant, violation "
            "or unclear with a severity, an explanation and citations into the checked document. "
            "Absence of evidence is reported as unclear, never as a violation."),
        "schema": {
            "type": "object",
            "properties": {
                "rules_document_id": _str(
                    "The CHECKLIST: the document whose ValidationRule/Exception units are read "
                    "as the rules to enforce."),
                "checked_document_id": _str(
                    "The POLICY: the document that is judged, and from which evidence is "
                    "retrieved. This is the document that can be found non-compliant."),
                "max_rules": {"type": "integer", "minimum": 1, "maximum": 20, "default": 20,
                              "description": "Cap on how many rules to assess (default 20)."},
            },
            "required": ["rules_document_id", "checked_document_id"],
        },
        "handler": lambda a: validation_service.validate(
            a["rules_document_id"], a["checked_document_id"], int(a.get("max_rules") or 20)),
    },
}

if _M1_READY:
    TOOLS.update({
        "generate_skill": {
            "description": (
                "Compile an ingested document into a reusable SKILL.md — a distilled, structured "
                "briefing on the document's domain (concepts, terminology, rules, procedures) "
                "rather than an answer to one question. Returns the markdown plus the token cost "
                "of producing it. Publish it to the registry to make it loadable later."),
            "schema": {
                "type": "object",
                "properties": {
                    "document_id": _str("The document to compile into a skill."),
                    "domain": _str(
                        "Slug naming the knowledge domain, e.g. 'swift-mt103'. Becomes the "
                        "skill's identity in the registry."),
                },
                "required": ["document_id", "domain"],
            },
            "handler": lambda a: skill_service.generate(a["document_id"], a["domain"]),
        },
        "search_registry": {
            "description": (
                "Search the registry of published skills by keyword and get back matching skill "
                "metadata with a relevance score. Use this to discover whether the knowledge you "
                "need has already been compiled, then load the best match with load_skill."),
            "schema": {
                "type": "object",
                "properties": {
                    "query": _str("Free-text search over skill names, descriptions and tags."),
                    "top_k": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10,
                              "description": "Maximum number of matches to return (default 10)."},
                },
                "required": ["query"],
            },
            "handler": lambda a: registry_service.search(a["query"], int(a.get("top_k") or 10)),
        },
        "load_skill": {
            "description": (
                "Load a published skill's full SKILL.md and metadata by domain slug. Read the "
                "returned markdown into your context to work in that domain without querying "
                "the source document one question at a time."),
            "schema": {
                "type": "object",
                "properties": {"domain": _str(
                    "The skill's domain slug, e.g. 'swift-mt103'. Get it from search_registry.")},
                "required": ["domain"],
            },
            "handler": lambda a: registry_service.load_skill(a["domain"]),
        },
    })
