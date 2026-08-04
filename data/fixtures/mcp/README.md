# MCP tool transcripts — demo insurance (owner: M3)

If Claude Desktop misbehaves on stage, show these instead of debugging live.

```bash
python scripts/smoke_m3.py --live --dump-mcp     # regenerate with real Claude calls
```

**Regenerate before the demo.** The files currently checked in were produced in
offline mode (scripted fake LLM, hashing-fallback embeddings) purely to pin the
JSON *shape* of each tool. The wording of `answer` / `explanation` in
`query_document.json` and `validate_document.json` is therefore not real model
output — `compress_document.json` is real either way, since it is pure projection
over the manifest and involves no LLM.

`generate_skill`, `search_registry` and `load_skill` have no file yet: they are
backed by M1's Day-2 services. Once those land, the same command writes all six.
