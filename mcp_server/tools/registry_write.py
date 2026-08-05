"""Registry write tools — owner: Member A (11_MEM_A.MD P2).

Gated by `SKE_ALLOW_WRITE`. When it is off, this module registers **no tools at all**:
the product profile in `claude_desktop_config.json` physically cannot mutate the registry,
which is the cheapest honest authorisation story available in a build with no auth layer.

No logic here — every rule (metadata precedence, "don't hand-edit a generated skill",
version bumping) lives in `backend/services/skill_service.py` and is shared with REST.
"""
from __future__ import annotations

import logging

from backend.services import skill_service
from mcp_server import roles

log = logging.getLogger("mcp_server.tools.registry_write")


def _str(desc: str) -> dict:
    return {"type": "string", "description": desc}


def _list(desc: str) -> dict:
    return {"type": "array", "items": {"type": "string"}, "description": desc}


AUDIENCE_FIELD = {
    "type": "array",
    "items": {"type": "string", "enum": list(roles.KNOWN_ROLES)},
    "description": ("Which teams may see this skill. Defaults to [\"all\"]. Listing \"all\" "
                    "alongside a specific team is collapsed to [\"all\"]."),
}

_WRITE_TOOLS: dict[str, dict] = {
    "publish_capability_skill": {
        "description": (
            "Author a new CAPABILITY skill — a reusable procedure over these tools, written as "
            "markdown with YAML frontmatter — and publish it to the registry. Use this to turn a "
            "workflow you just worked out into a durable asset other sessions can load. Knowledge "
            "skills are NOT created this way: compile those from a document with generate_skill."),
        "schema": {
            "type": "object",
            "properties": {
                "domain": _str("Slug naming the workflow, e.g. 'release-readiness-review'. "
                               "Becomes the skill's identity and its folder name."),
                "name": _str("Human-readable name. Defaults to the domain slug."),
                "description": _str("One sentence stating when an agent should load this skill."),
                "skill_md": _str("The full SKILL.md, starting with YAML frontmatter "
                                 "(name, description, type: capability)."),
                "tags": _list("Search keywords."),
                "audience": AUDIENCE_FIELD,
                "requires_tools": _list("The tools this procedure composes, in call order."),
                "operates_on": _list("What the procedure runs over, e.g. "
                                     "['any two registered knowledge bases']."),
            },
            "required": ["domain", "skill_md"],
        },
        "handler": lambda a: skill_service.create_or_update(
            a["domain"], dict(a, type="capability"), allow_create=True),
    },
    "update_skill": {
        "description": (
            "Edit a published skill's metadata — description, tags, audience — and, for capability "
            "skills only, its markdown. Bumps the version. A generated knowledge skill's markdown "
            "is read-only: regenerate it from its source document instead, so it cannot silently "
            "drift from the document it claims to describe."),
        "schema": {
            "type": "object",
            "properties": {
                "domain": _str("The skill's domain slug."),
                "name": _str("New human-readable name."),
                "description": _str("New one-sentence description."),
                "skill_md": _str("Replacement SKILL.md. Capability skills only."),
                "tags": _list("Replacement tag list."),
                "audience": AUDIENCE_FIELD,
                "requires_tools": _list("Replacement tool list (capability skills)."),
                "operates_on": _list("Replacement inputs list (capability skills)."),
            },
            "required": ["domain"],
        },
        "handler": lambda a: skill_service.create_or_update(
            a["domain"], {k: v for k, v in a.items() if k != "domain"}, allow_create=False),
    },
    "delete_skill": {
        "description": (
            "Remove a skill from the registry by domain slug. The source document and its search "
            "index are untouched, so a deleted knowledge skill can be recompiled with "
            "generate_skill at any time."),
        "schema": {
            "type": "object",
            "properties": {"domain": _str("The skill's domain slug.")},
            "required": ["domain"],
        },
        "handler": lambda a: skill_service.delete(a["domain"]),
    },
}

if roles.allow_write():
    TOOLS: dict[str, dict] = _WRITE_TOOLS
else:
    TOOLS = {}
    log.info("[registry_write] write tools disabled (%s) — set SKE_ALLOW_WRITE=1 to enable",
             roles.describe())
