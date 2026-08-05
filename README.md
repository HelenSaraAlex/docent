# Semantic Knowledge Engine

> **RAG answers one question. A skill teaches the model the whole domain — and we
> generate the skill automatically from the source document.**

Most retrieval systems redo the expensive semantic work on every question, and lock
what they learn inside one application's index. This engine does the work **once, at
ingestion**, and emits two durable artifacts from a single source document:

1. a **Semantic Index** — typed, summarised, embedded units that answer questions with
   verbatim citations, and
2. a **SKILL.md knowledge pack** — a compiled, portable brief any Claude agent can load.

Both are reachable over REST *and* over MCP, from the same service layer, so the two
surfaces cannot drift.

---

## What it does

| Capability | Where you see it |
|---|---|
| Parse a PDF/Markdown doc into a section tree of semantic units | Tab 1 · ingest stepper |
| Classify every unit (Definition, ValidationRule, Warning, …) and summarise it | content-type badges everywhere |
| Answer questions from retrieved units only, with clickable citations | Tab 1 · answer + retrieved sections |
| Refuse when the document doesn't contain the answer | Tab 1 · "Not found in the provided document." |
| Compile the whole document into a SKILL.md | Tab 2 · generate + publish |
| Store, search and load skills — knowledge *and* capability types | Tab 3 · registry |
| Check one document against another document's rules | Tab 4 · cross-document validation |
| Drive all of it from an agent | MCP server, six tools |

---

## Architecture

```
                    ┌──────────────────────────── frontend/ (React + Vite) ───┐
                    │  Tab 1 Query   Tab 2 Skill   Tab 3 Registry  Tab 4 Validate │
                    └───────────────────────────┬─────────────────────────────┘
                                                │  fetch, JSON, CORS open
┌───────────────────────────────────────────────▼─────────────────────────────┐
│ backend/app.py — FastAPI, tolerant router mounting, GET /api/health         │
│   routes/  documents · query · validation · skills · registry  (thin)       │
├────────────────────────────────────────────────────────────────────────────┤
│ backend/services/   ingestion · query · validation · skill · registry       │
│                     ALL the logic lives here — one layer, two adapters      │
├──────────────┬───────────────┬──────────────┬───────────────┬──────────────┤
│ parser/      │ enrichment/   │ embeddings/  │ vector_store/ │ llm/         │
│ PDF + MD →   │ Claude Haiku  │ MiniLM-L6    │ ChromaDB      │ the only     │
│ Block →      │ types +       │ 384-dim,     │ semantic_     │ place that   │
│ Section →    │ summaries +   │ normalised   │ units         │ calls        │
│ SemanticUnit │ keywords      │              │ collection    │ Anthropic    │
├──────────────┴───────────────┴──────────────┴───────────────┴──────────────┤
│ skill_generator/ map-reduce → SKILL.md        registry/ skills + search     │
└───────────────────────────────▲────────────────────────────────────────────┘
                                │ same services, in-process
                 ┌──────────────┴───────────────┐
                 │ mcp_server/server.py (stdio) │  ← Claude Desktop
                 └──────────────────────────────┘
```

Data on disk (all of `data/` is gitignored except `data/fixtures/`):

```
data/uploads/    the raw file + {id}.meta.json (filename, title, checksum)
data/manifests/  {document_id}.json — the canonical DocumentManifest
data/status/     {document_id}.json — the ingest progress the UI polls
data/chroma/     the vector index
data/cache/enrich/  {content_hash}.json — why the tenth re-ingest is free
registry/skills/    <domain>/SKILL.md + metadata.json
```

---

## Setup

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # Windows: copy .env.example .env
# then put your key in .env:  ANTHROPIC_API_KEY=sk-...

# pre-warm the local models (~90MB each) — do NOT leave this until demo day
python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
           SentenceTransformer('all-MiniLM-L6-v2'); \
           CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')"
```

Everything runs **from the repo root** — absolute imports (`from backend.models.core
import …`) depend on it.

## Run

```bash
# backend
uvicorn backend.app:app --reload --port 8000          # http://localhost:8000/api/health

# frontend
cd frontend && npm install
npm run dev          # mock mode  — fixtures only, no backend needed  (VITE_MOCK=1)
npm run dev:live     # live mode  — talks to http://localhost:8000/api (VITE_MOCK=0)

# mcp server (stdio — prints nothing to stdout by design)
python -m mcp_server.server
```

`GET /api/health` lists every router that mounted plus any that failed to import.
Routers mount tolerantly, so a broken module never blocks another demo path — if a
router is missing from that list, find its owner.

### Seed data without a real PDF

```bash
python scripts/make_fixtures.py     # installs fixsample001 / aaa111 / bbb222 into data/manifests/
python scripts/smoke_store.py       # embed + query them to prove the index works
```

| Fixture id | What it is |
|---|---|
| `fixsample001` | Swift MT103 message specification — 37 units across all 9 content types |
| `aaa111` | Payments Policy v3 — **the document being checked** |
| `bbb222` | Compliance Checklist — **the document holding the rules**, `validates → aaa111` |

---

## Frontend notes

- **Mock mode is a first-class fallback**, not just a dev convenience. Every response
  is served from `frontend/src/fixtures/*.json`, which are derived from the real
  fixture manifests, so unit ids and section paths match what the live API returns.
  Keep a second browser tab in mock mode open during the demo.
- Mode is selected by the Vite **mode** (`--mode mock` / `--mode live`, wired into the
  npm scripts) rather than an inline `VITE_MOCK=1` prefix, because that prefix isn't
  portable to PowerShell. The resolution lives in `frontend/vite.config.js`.
- Point at a different backend with `VITE_API_BASE=...` in a local `frontend/.env`
  — an explicit env var always wins over the mode default.
- Zero UI dependencies beyond React: the SKILL.md preview uses a small local
  markdown renderer (`src/components/Markdown.jsx`) and no HTML is ever injected.
- Response shapes are frozen in `00_INTEGRATION_CONTRACT.md` §8. If a live response
  disagrees with its fixture, the endpoint is wrong, not the fixture — report it to
  the owner rather than patching the UI.

### Request bodies that are easy to get wrong

```jsonc
POST /api/query
{ "question": "...", "document_id": "fixsample001",
  "filters": { "content_type": ["ValidationRule"] },   // NESTED under `filters`
  "top_k": 5 }

POST /api/validate
{ "rules_document_id":  "bbb222",    // the checklist — we READ the rules FROM here
  "checked_document_id": "aaa111",   // the policy — we JUDGE this one
  "max_rules": 20 }

POST /api/skills/publish
{ "document_id": "...", "domain": "...", "skill_md": "...",
  "metadata": { "name": "...", "description": "...", "tags": [], "concept_count": 0 } }
  // the service always overwrites type/domain/source_document/source_checksum/
  // created_at/version — don't send them
```

---

## MCP · Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "semantic-knowledge-engine": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/absolute/path/to/semantic-knowledge-engine",
      "env": { "ANTHROPIC_API_KEY": "sk-..." }
    }
  }
}
```

Use an **absolute** `cwd` (imports resolve from the repo root) and an absolute Python
path if you're in a venv.

| Tool | Input | What it does |
|---|---|---|
| `query_document` | `{question, document_id?, content_types?, top_k?}` | Grounded, cited answer over the semantic index |
| `compress_document` | `{document_id}` | Compact structural summary of a document — section paths, unit counts, type counts |
| `generate_skill` | `{document_id, domain}` | Compile the document into a SKILL.md |
| `search_registry` | `{query, top_k?}` | Find a published skill |
| `load_skill` | `{domain}` | Return a skill's SKILL.md + metadata |
| `validate_document` | `{rules_document_id, checked_document_id}` | Check the second document against the first document's rules |

Suggested agent script: *compress* → *query* → *generate_skill* → *search_registry* →
*load_skill* → *validate_document*. Same services as the REST API, no duplicated logic.

### Every skill is also a tool

Beyond the six fixed tools, **each published skill gets its own tool**, rebuilt every time
the client lists tools:

| Tool | Input | What it does |
|---|---|---|
| `list_skills` | `{audience?}` | The catalogue: every visible skill, its type, and the tool name that loads it |
| `skill_<domain>` | `{question?}` | No question → the whole SKILL.md. With a question, on a knowledge skill → a grounded, cited answer scoped to that skill's source document |
| `publish_capability_skill` | `{domain, skill_md, …}` | Author a new capability skill (write tools only, see below) |
| `update_skill` | `{domain, …}` | Edit metadata; markdown for capability skills only |
| `delete_skill` | `{domain}` | Remove a registry entry (the source document is untouched) |

So `swift-mt103` shows up as `skill_swift_mt103`. If a skill's source document changed
since it was compiled, the tool description and the response both say so — an agent should
never act on superseded rules without being told.

**Publish a skill, then restart Claude Desktop** (or reconnect the server) to see its tool:
the tool list is rebuilt per `list_tools()` call, but the client caches it for the session.

### Per-team profiles

Two environment variables scope the surface, so each team connects to its own profile of
the *same* server:

| Variable | Values | Effect |
|---|---|---|
| `SKE_ROLE` | `all` (default), `developer`, `product`, `compliance` | Only skills whose `audience` includes this role (or `all`) become tools |
| `SKE_ALLOW_WRITE` | `0` (default), `1` | Whether `publish_capability_skill` / `update_skill` / `delete_skill` exist at all |

```json
{
  "mcpServers": {
    "docent-dev": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/absolute/path/to/docent",
      "env": { "ANTHROPIC_API_KEY": "sk-...", "SKE_ROLE": "developer", "SKE_ALLOW_WRITE": "1" }
    },
    "docent-product": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/absolute/path/to/docent",
      "env": { "ANTHROPIC_API_KEY": "sk-...", "SKE_ROLE": "product" }
    }
  }
}
```

The dev profile lists the developer-audience skills plus the three write tools; the product
profile lists neither. Set a skill's audience when you publish it, or in the Registry tab.

> **This is scoping, not security.** There is no authentication in this build — anyone who
> can edit the config can change `SKE_ROLE`. The `audience` list is deliberately the shape a
> real ACL would take, so the upgrade path is authentication at the edge rather than a data
> migration.

Server logs go to **stderr** (stdout is the JSON-RPC transport). On macOS:
`~/Library/Logs/Claude/mcp-server-*.log`; on Windows: `%APPDATA%\Claude\logs\`. The startup
line reports the profile: `[mcp] serving 12 tools over stdio: …`.

---

## Known limitations

Stated honestly, because a prototype that admits its edges is more credible than one
that doesn't:

- **Validation is advisory and human-in-the-loop.** The report is a reviewer's
  worklist, not a compliance sign-off. Absence of evidence is reported as `unclear`,
  never as a violation.
- **PDF-first.** Markdown works; DOCX and HTML extractors are not built.
- Heading inference on PDFs is heuristic (clause numbers take priority over font
  size). A badly typeset document produces a shallower tree.
- **No auth, no multi-tenancy, no rate limiting.** CORS is fully open.
- Skill generation and validation both cost real Claude tokens; `max_rules` is capped
  at 20 and skills are capped at ~12 map calls to keep latency demo-shaped.
- Change-impact analysis across two knowledge bases is seeded as a *capability skill*
  in the registry, not implemented as a service.
- No unit tests — `data/fixtures/api/*.json` and mock mode are the contract check.

## Repo map

| Owner | Area |
|---|---|
| **M1** | `parser/`, `backend/models/`, `backend/config.py`, fixtures → `skill_generator/`, `registry/`, `/skills/*`, `/registry/*` |
| **M2** | `embeddings/`, `enrichment/`, `vector_store/`, `ingestion_service`, `/documents/*`, `backend/app.py` |
| **M3** | `llm/`, `query_service`, `validation_service`, `/query`, `/validate`, `mcp_server/` |
| **M4** | `frontend/`, `README.md`, `DEMO_SCRIPT.md` |

Never edit another member's files — importing them is expected and encouraged.
`00_INTEGRATION_CONTRACT.md` is the single source of truth for everything that
crosses a boundary; §4–§9 are frozen.
