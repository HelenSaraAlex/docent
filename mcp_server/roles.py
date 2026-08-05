"""Role scoping for the MCP surface — owner: Member A (11_MEM_A.MD P2).

Two environment variables, read from the server process:

    SKE_ROLE=all|developer|product|compliance    # default all — filters skill tools
    SKE_ALLOW_WRITE=0|1                          # default 0 — gates the write tools

One server entry per team in `claude_desktop_config.json`, same code, different env — the
developer profile sees the code-domain skills and the write tools, the product profile
sees neither. See README.

**This is scoping, not security.** There is no authentication in this build: anyone who
can edit the config can change the role. The `audience` list on a skill is deliberately
the shape a real ACL would take, so the upgrade path is authentication at the edge rather
than a data migration.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger("mcp_server.roles")

ALL = "all"
KNOWN_ROLES = (ALL, "developer", "product", "compliance")


def role() -> str:
    """The role this server process serves. Unknown values fall back to `all` loudly."""
    raw = (os.getenv("SKE_ROLE") or ALL).strip().lower()
    if raw not in KNOWN_ROLES:
        log.warning("[roles] SKE_ROLE=%r is not one of %s — serving 'all'", raw, KNOWN_ROLES)
        return ALL
    return raw


def audience_filter() -> str | None:
    """What to pass as `audience` downstream. None means "no filtering"."""
    r = role()
    return None if r == ALL else r


def allow_write() -> bool:
    """Whether this process may mutate the registry."""
    return (os.getenv("SKE_ALLOW_WRITE") or "0").strip() in ("1", "true", "yes", "on")


def describe() -> str:
    return f"role={role()} write={'on' if allow_write() else 'off'}"
