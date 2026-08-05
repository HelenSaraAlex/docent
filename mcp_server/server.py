"""MCP server, stdio transport — owner: M3 (phase 1) · FROZEN from phase-2 §3.1 onward.

    python -m mcp_server.server        # from the repo root

NOTE the package name: mcp_server/, NOT mcp/. requirements.txt installs a PyPI
package named `mcp`; a top-level mcp/ directory shadows it and
`from mcp.server import Server` silently imports this file instead (contract §2).

Since the phase-2 integration commit this file is a **transport and an aggregator**,
nothing else. Tools live in `mcp_server/tools/*.py`, one module per owner, and each
module exposes:

    TOOLS: dict[str, dict]              # {name: {description, schema, handler}}
    dynamic_tools() -> dict[str, dict]  # OPTIONAL, recomputed on every list_tools()

That `dynamic_tools` hook is how per-skill tools appear as skills are published,
without anyone editing this file again. Modules are imported tolerantly, exactly like
`backend/app.py` mounts routers: a broken module costs its own tools and nothing else.

Two rules this file lives by:

- **stdout is the transport.** Every byte of logging goes to stderr. A stray
  print() corrupts the JSON-RPC stream and produces a baffling client-side
  failure — the classic stdio-MCP mistake.
- **The schema IS the agent's documentation.** Every tool and every parameter
  carries a real description, because that text is all the model gets.
"""
from __future__ import annotations

import asyncio
import importlib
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

server = Server("semantic-knowledge-engine")

# One module per owner. Order matters only for name collisions, and there are none.
TOOL_MODULES = ("core", "skills_dyn", "registry_write", "analysis", "sources")

TOOLS: dict[str, dict] = {}
_PROVIDERS: list[Callable[[], dict]] = []

for _mod in TOOL_MODULES:
    try:
        _m = importlib.import_module(f"mcp_server.tools.{_mod}")
        _static = getattr(_m, "TOOLS", {}) or {}
        _clash = set(_static) & set(TOOLS)
        if _clash:
            log.warning("[mcp] %s redefines %s — first definition wins", _mod, sorted(_clash))
            _static = {k: v for k, v in _static.items() if k not in TOOLS}
        TOOLS.update(_static)
        _provider = getattr(_m, "dynamic_tools", None)
        if callable(_provider):
            _PROVIDERS.append(_provider)
        log.info("[mcp] tools.%s loaded (%d static%s)",
                 _mod, len(_static), ", dynamic" if callable(_provider) else "")
    except Exception as e:      # noqa: BLE001 — one bad module must not kill the server
        log.warning("[mcp] tool module %s not loaded: %s: %s", _mod, type(e).__name__, e)


def _dynamic() -> dict[str, dict]:
    """Recompute provider tools. Called per list_tools()/call_tool() — cheap by contract."""
    out: dict[str, dict] = {}
    for provider in _PROVIDERS:
        try:
            for name, spec in (provider() or {}).items():
                if name in TOOLS or name in out:
                    continue                    # a static tool always wins
                out[name] = spec
        except Exception as e:      # noqa: BLE001
            log.warning("[mcp] dynamic tool provider failed: %s: %s", type(e).__name__, e)
    return out


def registry() -> dict[str, dict]:
    """The tool surface as of right now: static tools plus everything dynamic."""
    merged = dict(TOOLS)
    merged.update(_dynamic())
    return merged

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
    current = registry()
    log.info("[mcp] list_tools -> %d tools", len(current))
    return [Tool(name=name, description=spec["description"], inputSchema=spec["schema"])
            for name, spec in current.items()]


def _missing(spec: dict, args: dict) -> list[str]:
    required = spec["schema"].get("required", [])
    return [k for k in required if not str(args.get(k) or "").strip()]


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any] | None) -> list[TextContent]:
    """Validate args, call the service off the event loop, return JSON text.

    Errors come back as a JSON {"error": ...} payload rather than killing the
    connection: an agent can read that and try something else.
    """
    args = dict(arguments or {})
    current = registry()
    spec = current.get(name)
    if spec is None:
        return _text({"error": f"unknown tool {name!r}", "available": sorted(current)})
    missing = _missing(spec, args)
    if missing:
        return _text({"error": f"missing required argument(s): {', '.join(missing)}"})
    try:
        handler: Callable[[dict], Any] = spec["handler"]
        result = await anyio.to_thread.run_sync(lambda: handler(args))
        log.info("[mcp] %s ok", name)
        return _text(result)
    except FileNotFoundError as e:
        return _text({"error": f"document not found: {e}"})
    except PermissionError as e:
        return _text({"error": f"not permitted for this role: {e}"})
    except NotImplementedError as e:
        return _text({"error": f"tool not available yet: {e}"})
    except Exception as e:      # noqa: BLE001 — never take the server down over one call
        log.exception("[mcp] %s failed", name)
        return _text({"error": f"{type(e).__name__}: {e}"})


def _text(payload: Any) -> list[TextContent]:
    return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str))]


async def _run() -> None:
    current = registry()
    log.info("[mcp] serving %d tools over stdio: %s", len(current), ", ".join(sorted(current)))
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
