"""B's MCP tool modules (12_MEM_B.MD §5.5): analysis.py, sources.py.

Each module exports a module-level `TOOLS: dict[str, dict]` (name -> {description,
schema, handler}), same shape `mcp_server/server.py` already uses inline for the
frozen six tools. `server.py` merges these in behind an import guard so a broken
or missing module here never takes the other tools down.
"""
