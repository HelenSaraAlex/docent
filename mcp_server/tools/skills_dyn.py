"""Every published skill, exposed as its own MCP tool — owner: Member A (11_MEM_A.MD P2).

`dynamic_tools()` is recomputed on every `list_tools()`, so publishing a skill and
reconnecting the client is enough to see it: no restart of the *server code*, no edit to
`server.py`.

What a skill tool does when called:

- no `question` -> return the whole SKILL.md. That is the "teach me this domain" path,
  and it is what a capability skill always returns, because a procedure is not a corpus.
- with a `question`, for a **knowledge** skill whose source document is still ingested ->
  run the real grounded query pipeline scoped to that document. The skill becomes a
  *scoped retrieval tool* with citations, which is far more useful to an agent than a
  wall of markdown.
- if the skill is **stale** (its source document changed since it was compiled), say so in
  the payload. An agent acting on superseded rules without a warning is the exact failure
  mode this system exists to prevent.

Role scoping (`SKE_ROLE`) is applied here via `registry_service.visible_to` — the same
function the REST layer and the UI use. Never reimplement that rule.
"""
from __future__ import annotations

import logging
import re

from backend.services import registry_service
from mcp_server import roles

# NOTE: query_service is imported lazily inside the handler, never at module import.
# It pulls in chromadb + sentence-transformers; if that stack is missing or broken, the
# skill tools must still load and still be able to return their SKILL.md.

log = logging.getLogger("mcp_server.tools.skills_dyn")

TOOL_PREFIX = "skill_"
MAX_TOOL_NAME = 64
SNIPPET_CHARS = 400
_NAME_SAFE = re.compile(r"[^a-z0-9_]+")

STALE_WARNING = ("The source document changed after this skill was compiled — treat its "
                 "specifics as possibly out of date and verify with query_document.")


def tool_name(domain: str) -> str:
    """`swift-mt103` -> `skill_swift_mt103`. MCP tool names have to be identifier-safe."""
    slug = _NAME_SAFE.sub("_", str(domain or "").strip().lower()).strip("_") or "unnamed"
    return (TOOL_PREFIX + slug)[:MAX_TOOL_NAME]


# --------------------------------------------------------------------------- #
# static: the catalogue
# --------------------------------------------------------------------------- #

def _list_skills(args: dict) -> dict:
    audience = args.get("audience") or roles.audience_filter()
    rows = registry_service.list_skills(audience=audience)
    return {
        "role": roles.role(),
        "count": len(rows),
        "skills": [{
            "tool": tool_name(m.get("domain") or m.get("name")),
            "domain": m.get("domain"),
            "name": m.get("name"),
            "type": m.get("type"),
            "description": m.get("description"),
            "audience": m.get("audience") or ["all"],
            "tags": m.get("tags") or [],
            "concept_count": m.get("concept_count"),
            "version": m.get("version"),
            "stale": bool(m.get("stale")),
        } for m in rows],
    }


TOOLS: dict[str, dict] = {
    "list_skills": {
        "description": (
            "List every skill in the registry that this session is allowed to see, with the "
            "name of the dedicated tool that loads each one. Knowledge skills teach a document's "
            "domain; capability skills describe a procedure over the other tools. Call this "
            "first to find out what knowledge is already compiled before querying documents "
            "one question at a time."),
        "schema": {
            "type": "object",
            "properties": {
                "audience": {
                    "type": "string",
                    "enum": list(roles.KNOWN_ROLES),
                    "description": ("Only list skills for this team. Defaults to the role this "
                                    "server was started with."),
                },
            },
        },
        "handler": _list_skills,
    },
}


# --------------------------------------------------------------------------- #
# dynamic: one tool per skill
# --------------------------------------------------------------------------- #

def _describe(meta: dict) -> str:
    kind = str(meta.get("type") or "knowledge")
    bits = [f"[{kind}]", str(meta.get("description") or f"The {meta.get('domain')} domain.")]
    # The suffix is unconditional: a capability skill silently dropping it made the
    # tool list inconsistent, and "a procedure, not a corpus" is exactly what the model
    # needs to know before it decides whether to ask this tool a question.
    count = int(meta.get("concept_count") or 0)
    bits.append(f"({count} compiled concepts)" if count
                else "(a procedure — no compiled concepts; ask it for the workflow)")
    if meta.get("stale"):
        bits.append("(WARNING: source document has changed since this skill was compiled)")
    return " ".join(bits)


def _handler(domain: str):
    def run(args: dict) -> dict:
        question = str(args.get("question") or "").strip()
        entry = registry_service.load_skill(domain)          # FileNotFoundError -> tool error
        meta = entry["metadata"]
        payload: dict = {
            "skill": domain,
            "type": meta.get("type"),
            "version": meta.get("version"),
            "stale": bool(meta.get("stale")),
        }
        if meta.get("stale"):
            payload["warning"] = STALE_WARNING

        source = meta.get("source_document")
        if question and meta.get("type") == "knowledge" and source:
            try:
                from backend.services import query_service

                answer = query_service.query(question, document_id=source)
                payload.update({
                    "question": question,
                    "answer": answer.get("answer"),
                    "citations": answer.get("citations", []),
                    "token_usage": answer.get("token_usage"),
                    "source_document": source,
                    "skill_excerpt": entry["skill_md"][:SNIPPET_CHARS],
                })
                return payload
            except Exception as e:      # noqa: BLE001 — fall back to the markdown, never fail
                log.warning("[skills_dyn] %s query failed, returning SKILL.md: %s: %s",
                            domain, type(e).__name__, e)
                payload["note"] = (f"grounded query unavailable ({type(e).__name__}); "
                                   "returning the compiled skill instead")

        payload["skill_md"] = entry["skill_md"]
        payload["metadata"] = meta
        return payload

    return run


def dynamic_tools() -> dict[str, dict]:
    """One tool per skill visible to this role. Never raises — a broken registry costs tools."""
    out: dict[str, dict] = {}
    try:
        rows = registry_service.list_skills(audience=roles.audience_filter())
    except Exception as e:      # noqa: BLE001
        log.warning("[skills_dyn] registry unavailable: %s: %s", type(e).__name__, e)
        return out

    for meta in rows:
        domain = str(meta.get("domain") or meta.get("name") or "").strip()
        if not domain:
            continue
        name = tool_name(domain)
        if name in out:
            log.warning("[skills_dyn] tool name collision on %s — skipping %s", name, domain)
            continue
        out[name] = {
            "description": _describe(meta),
            "schema": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": (
                            "Optional. Ask something specific and get a grounded, cited answer "
                            "from this skill's source document. Omit it to load the whole "
                            "compiled skill into your context."),
                    },
                },
            },
            "handler": _handler(domain),
        }
    log.info("[skills_dyn] %d skill tool(s) for %s", len(out), roles.describe())
    return out
