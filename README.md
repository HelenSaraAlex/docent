# Semantic Knowledge Engine

> **PLACEHOLDER — owner: M4.** Replace with the real README (setup, demo walkthrough,
> Claude Desktop MCP config snippet supplied by M3).

Compile a document's semantics **once**, at ingestion, into two durable artifacts:
a **Semantic Index** (typed, embedded, citable units) and a **SKILL.md** knowledge pack.

> *RAG answers one question. A skill teaches the model the whole domain — and we
> generate the skill automatically from the source document.*

## Read these first

- `00_INTEGRATION_CONTRACT.md` — the single source of truth for everything that
  crosses a person's boundary. Frozen at Hour 1 of Day 1.
- `SEMANTIC_KNOWLEDGE_ENGINE_DESIGN.md` — the technical design doc all `§n`
  references point to.
- Your own module doc (`01_`–`04_`) — what *you* build.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # Windows: copy .env.example .env
# pre-warm the local models (~90MB each) -- do NOT leave this until demo day
python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
           SentenceTransformer('all-MiniLM-L6-v2'); \
           CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')"
```

## Run

```bash
# backend  (always from the repo root -- absolute imports depend on it)
uvicorn backend.app:app --reload --port 8000          # http://localhost:8000/api/health

# frontend
cd frontend && npm install && npm run dev             # http://localhost:5173

# mcp server (stdio)
python -m mcp_server.server
```

`GET /api/health` lists every router that mounted. Routers mount tolerantly, so a
broken module never blocks anyone else's demo path — if yours is missing from that
list, it failed to import.

## Fixtures — nobody blocks anybody

```bash
python scripts/make_fixtures.py     # installs fixsample001 / aaa111 / bbb222 into data/manifests/
```

`data/fixtures/api/*.json` **is the contract test.** If your real endpoint's
response doesn't match its fixture, your endpoint is wrong, not the fixture.

## Ownership

| Owner | Area |
|---|---|
| **M1** | `parser/`, `backend/models/`, config, fixtures → Day 2: `skill_generator/`, `registry/` |
| **M2** | `embeddings/`, `enrichment/`, `vector_store/`, ingestion, `backend/app.py` |
| **M3** | `llm/`, query + validation services, `mcp_server/` |
| **M4** | `frontend/`, `README.md`, `DEMO_SCRIPT.md` |

Never edit another member's files — importing them is expected and encouraged.
