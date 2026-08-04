"""MCP server, stdio transport — owner: M3. STUB.

    python -m mcp_server.server

NOTE the package name: mcp_server/, NOT mcp/. requirements.txt installs a PyPI
package named `mcp`; a top-level mcp/ directory shadows it and
`from mcp.server import Server` silently imports this file instead (contract §2).

Imports backend.services in-process — NO logic of its own. Six tools (contract §9):
  query_document · compress_document · generate_skill ·
  search_registry · load_skill · validate_document
"""
from __future__ import annotations


def main() -> None:
    raise NotImplementedError("M3: mcp_server/server.main")


if __name__ == "__main__":
    main()
