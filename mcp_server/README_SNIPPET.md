# MCP server — Claude Desktop wiring (M3 → M4 for `README.md`)

Six tools over stdio, backed by the same `backend/services` the REST API calls.
No duplicated logic: REST and MCP cannot drift.

## Run it standalone

```bash
python -m mcp_server.server        # from the repo root — stdio, no output on stdout
```

## Claude Desktop config

`~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) ·
`%APPDATA%\Claude\claude_desktop_config.json` (Windows)

```json
{
  "mcpServers": {
    "semantic-knowledge-engine": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/absolute/path/to/semantic-knowledge-engine",
      "env": {"ANTHROPIC_API_KEY": "sk-..."}
    }
  }
}
```

- `cwd` **must** be absolute and point at the repo root — every import is absolute
  from there (`from backend.services import …`).
- In a venv, make `command` the absolute interpreter path
  (`/abs/path/.venv/bin/python`, or `...\.venv\Scripts\python.exe` on Windows).
  Claude Desktop does not inherit an activated venv.
- Restart Claude Desktop after editing; the tools appear under the plug icon.

## Tools

| Tool | Input | Backing service |
|---|---|---|
| `query_document` | `{question, document_id?, content_types?, top_k?}` | `query_service.query` |
| `compress_document` | `{document_id}` | `manifest_store` + `ingestion_service` |
| `generate_skill` | `{document_id, domain}` | `skill_service.generate` |
| `search_registry` | `{query, top_k?}` | `registry_service.search` |
| `load_skill` | `{domain}` | `registry_service.load_skill` |
| `validate_document` | `{rules_document_id, checked_document_id, max_rules?}` | `validation_service.validate` |

`generate_skill` / `search_registry` / `load_skill` are registered only if M1's
services import cleanly, so a late module never stops the server from starting.

## Rehearsed agent script (demo beat 5 — say these verbatim)

1. "Compress document `fixsample001` and tell me what's in it." → `compress_document`
2. "What are the validation rules for field 32A in that document?" → `query_document`
3. "Generate a skill for domain `swift-mt103` from it." → `generate_skill`
4. "Search the registry for `swift` and load the best match." → `search_registry` → `load_skill`
5. "Take the rules from `bbb222` and check `aaa111` against them." → `validate_document`
   (`rules_document_id = bbb222` = the checklist · `checked_document_id = aaa111` = the policy)

Closing line: *"Same services, no duplicated logic — REST and MCP can't drift."*

Insurance: `data/fixtures/mcp/*.json` holds saved output for each tool. Regenerate
with `python scripts/smoke_m3.py --live --dump-mcp`.
