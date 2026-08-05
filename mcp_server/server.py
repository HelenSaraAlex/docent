"""MCP server, stdio transport — owner: M3.

    python -m mcp_server.server        # from the repo root

NOTE the package name: mcp_server/, NOT mcp/. requirements.txt installs a PyPI
package named `mcp`; a top-level mcp/ directory shadows it and
`from mcp.server import Server` silently imports this file instead (contract §2).

Imports backend.services in-process — NO logic of its own. Six tools (contract §9):
  query_document · compress_document · generate_skill ·
  search_registry · load_skill · validate_document

Two rules this file lives by:

- **stdout is the transport.** Every byte of logging goes to stderr. A stray
  print() corrupts the JSON-RPC stream and produces a baffling client-side
  failure — the classic stdio-MCP mistake.
- **The schema IS the agent's documentation.** Every tool and every parameter
  carries a real description, because that text is all the model gets.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any, Callable

# stderr, before anything else can grab the root logger and point it at stdout.
logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("mcp_server")

import anyio
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from backend.services import ingestion_service, manifest_store, query_service, validation_service

# Import guard (M3 doc P3): M1's Day-2 modules are optional. If they are late or
# broken, the server still starts and the other four tools still work.
try:
    from backend.services import registry_service, skill_service

    _M1_READY = True
except Exception as e:      # noqa: BLE001
    registry_service = skill_service = None     # type: ignore[assignment]
    _M1_READY = False
    log.warning("skill/registry tools not registered: %s: %s", type(e).__name__, e)

server = Server("semantic-knowledge-engine")


# --------------------------------------------------------------------------- #
# compress_document — the only tool with a body, and it is pure projection
# --------------------------------------------------------------------------- #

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

# B's tools (12_MEM_B.MD §5.5): analyze_impact, list_sources, sync_source. Same import
# guard pattern as M1's block above — B's package being late or broken must not take
# the other five tools down with it.
try:
    from mcp_server.tools import analysis as _analysis_tools
    from mcp_server.tools import sources as _sources_tools

    TOOLS.update(_analysis_tools.TOOLS)
    TOOLS.update(_sources_tools.TOOLS)
except Exception as e:      # noqa: BLE001
    log.warning("impact/sources tools not registered: %s: %s", type(e).__name__, e)


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [Tool(name=name, description=spec["description"], inputSchema=spec["schema"])
            for name, spec in TOOLS.items()]


def _missing(name: str, args: dict) -> list[str]:
    required = TOOLS[name]["schema"].get("required", [])
    return [k for k in required if not str(args.get(k) or "").strip()]


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any] | None) -> list[TextContent]:
    """Validate args, call the service off the event loop, return JSON text.

    Errors come back as a JSON {"error": ...} payload rather than killing the
    connection: an agent can read that and try something else.
    """
    args = dict(arguments or {})
    spec = TOOLS.get(name)
    if spec is None:
        return _text({"error": f"unknown tool {name!r}",
                      "available": sorted(TOOLS)})
    missing = _missing(name, args)
    if missing:
        return _text({"error": f"missing required argument(s): {', '.join(missing)}"})
    try:
        handler: Callable[[dict], Any] = spec["handler"]
        result = await anyio.to_thread.run_sync(lambda: handler(args))
        log.info("[mcp] %s ok", name)
        return _text(result)
    except FileNotFoundError as e:
        return _text({"error": f"document not found: {e}"})
    except NotImplementedError as e:
        return _text({"error": f"tool not available yet: {e}"})
    except Exception as e:      # noqa: BLE001 — never take the server down over one call
        log.exception("[mcp] %s failed", name)
        return _text({"error": f"{type(e).__name__}: {e}"})


def _text(payload: Any) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str))]


async def _run() -> None:
    log.info("[mcp] serving %d tools over stdio: %s", len(TOOLS), ", ".join(sorted(TOOLS)))
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
