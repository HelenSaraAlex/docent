# Member B — Impact Analysis Service · Confluence Source with Incremental Refresh

**Read `10_INT_2.MD` first.** A drives the T+0:00 integration commit; you review it, because two of
its steps exist purely to unblock you (the `impact`/`sources` routers, and the scheduler hook in
`lifespan`).

**You own:** `sources/**` (new package), `backend/services/{impact_service,sync_service}.py`,
`backend/routes/{impact,sources}.py`, `mcp_server/tools/{analysis,sources}.py`,
`frontend/src/tabs/{ImpactTab,SourcesTab}.jsx`, `frontend/src/fixtures/{impact,sources}*.json`,
and **one additive function** in `backend/services/ingestion_service.py` (§5.3 of the contract).

**You must not edit after T+0:30:** `backend/app.py`, `mcp_server/server.py`,
`mcp_server/tools/core.py`, `frontend/src/{App.jsx,api.js,constants.js}`, anything under `registry/`,
`parser/`, `llm/`, `embeddings/`, `vector_store/`, `backend/models/`, and A's services/routes.

**Your two deliverables:** impact analysis as a real service (mirrors `validate`), and a Confluence
source whose refresh touches only what changed. The GitHub card is a 20-minute decoration at the end,
and it is the first thing you drop.

---

## P0 · T+0:00–0:30 — review the integration commit

Check three things before you say yes, because each one costs you an hour if it is wrong:

1. `backend/app.py`'s router loop includes `impact` and `sources`, and `lifespan` calls
   `sync_service.start_scheduler()` inside a `try/except`.
2. `mcp_server/tools/analysis.py` and `sources.py` exist with `TOOLS: dict = {}`.
3. `api.js` has your six client methods (`impact`, `sources`, `createSource`, `syncSource`,
   `patchSource`, `deleteSource`) and your two fixtures are imported. You will not be allowed to edit
   that file afterwards.

Write your fixtures in this commit too — `impact.json` and `sources.json`, matching §5.3/§5.4
byte-for-byte. They are what lets you build both tabs before the backend is finished.

---

## P1 · T+0:30–2:00 — `impact_service` (CP1 gate)

This is 80% a re-shoot of `validation_service.py`, which is good news: read that file first and copy
its skeleton. What carries over unchanged: `ThreadPoolExecutor(max_workers=4)`, batch-embedding all
units in one `get_provider().embed([...])` call, `where={"document_id": {"$eq": target}}` scoping,
`_coerce`-style defensive parsing, per-row failure isolation, `merge_usage`, and the `Timer` from
`query_service`.

### What changes

**Unit selection** — you are not reading rules, you are reading *changes*:

```python
CHANGE_TYPES = (ContentType.VALIDATION_RULE, ContentType.EXCEPTION,
                ContentType.SPECIFICATION, ContentType.DEFINITION)

def select_changes(manifest, max_units, changed_unit_ids=None) -> tuple[list[SemanticUnit], list[str]]:
    """changed_unit_ids (from a source refresh) wins: that is a true delta.
    Otherwise every typed unit, with the note 'no prior version available; treated all
    typed units as changes'. Never silently pretend a full scan is a delta."""
```

**The judge prompt** — the question is not "is this compliant" but "what has to change":

```
CHANGED POLICY UNIT (from "{base_title}", § {path}):
{content}

CURRENT DESIGN EXCERPTS (from "{target_title}"):
[1] (§ … | heading) …

Decide, using ONLY the excerpts:
- "impacted"  — an excerpt describes design that no longer satisfies the policy unit, or is silent
                where the policy now requires something explicit
- "no_change" — an excerpt already satisfies it
- "unclear"   — the excerpts do not address it. Use this rather than guessing; absence of
                evidence is NOT absence of impact.

Return JSON: {"status": …, "severity": "high"|"medium"|"low",
              "required_change": "<the concrete design change, imperative, <=2 sentences,
                                   or empty string when no_change>",
              "explanation": "<=2 sentences quoting the decisive wording>",
              "cited": [<excerpt numbers you relied on>]}
severity: high when the policy unit is mandatory ("must"/"shall") and unmet; medium when partial or
unclear on a mandatory unit; low otherwise.
```

**Row shape and summary** per §5.3: `change_unit_id`, `change_section_path`, `change_text`, `status`,
`severity`, `required_change`, `explanation`, `evidence_citations`. Sort `impacted` → `unclear` →
`no_change`, then by severity, then by section path — the same ordering rule `validate` uses, so Tab 4
and the Impact tab feel like one product. Summary counts are `total/impacted/unclear/no_change`.

Then `backend/routes/impact.py` — one POST, a Pydantic body, `FileNotFoundError`→404,
`ValueError`→400, under 15 lines. And `mcp_server/tools/analysis.py` — `analyze_impact` with real
prose in the schema, delegating to the service. No logic in either.

**CP1 gate (T+2:00):** `POST /api/impact` with `{"base_document_id":"bbb222",
"target_document_id":"aaa111"}` returns a report with at least one `impacted` row carrying citations
from both documents, and `notes` explaining that it was a full scan. Merge to `main`.

> Demo pairing note: the fixture pair is a checklist and a policy. If A's demo corpus has a product/design
> document, use that as `target` instead — impact reads best when the target really is a design doc.
> Ingest one small markdown "product design" page in P2 if nothing suitable exists; it costs 5 minutes
> through the existing upload endpoint.

---

## P2 · T+2:00–4:00 — Confluence source + incremental refresh (CP2 gate)

The demo sentence you are building toward: **"7 pages seen, 1 changed, 3 units upserted, 1 deleted."**

### `sources/` package layout

```
sources/
├── base.py            # SourcePage + SourceProvider protocol
├── providers/
│   ├── confluence_mcp.py    # talks to the configured Confluence MCP connector
│   └── fixture.py           # replays recorded pages, with two versions (cut-line #1)
├── html_to_md.py      # stdlib html.parser -> markdown. NO new dependency.
└── ids.py             # stable, content-independent document ids
```

```python
# sources/base.py
class SourcePage(BaseModel):
    page_id: str; title: str; version: int
    updated_at: str = ""; url: str = ""; body_html: str = ""; body_md: str = ""

class SourceProvider(Protocol):
    kind: str
    def list_pages(self, space: str) -> list[SourcePage]: ...   # cheap: metadata + version only
    def fetch_page(self, page_id: str) -> SourcePage: ...       # expensive: body included
```

`list_pages` must be the cheap call and `fetch_page` the expensive one — that split *is* the
incrementality. If your provider can only return everything at once, still compare versions before
converting and re-ingesting; the saving that matters most is enrichment and embedding, not the fetch.

```python
# sources/ids.py — the single most important line in your vertical
def source_document_id(kind: str, space: str, page_id: str) -> str:
    return doc_id(sha256_file(f"{kind}:{space}:{page_id}".encode()))
```

Content-independent on purpose. `ingestion_service.upload()` derives ids from the content checksum, so
an edited page would arrive as a brand-new document and the §17 unit diff would never fire — you would
demo a duplicate, not a delta.

### The one shared-file edit you are allowed

Add `upload_text(text, filename, document_id, title=None)` to `ingestion_service.py` exactly as
specified in contract §5.3: write `data/uploads/{document_id}.md` plus the same `.meta.json` contract
`upload()` writes (`document_id, filename, checksum, ext, title, created_at`), and return
`already_ingested=True` when the checksum on disk is unchanged so the caller can skip `ingest()`
entirely. ~20 lines, additive, no existing function touched. Do it in one commit with a message that
says so, and tell A in the channel when it lands.

### `backend/services/sync_service.py`

```python
def create_source(kind, space, label=None, domain=None, refresh_seconds=0) -> dict
def list_sources() -> list[dict]
def get_source(source_id) -> dict                      # + history
def patch_source(source_id, refresh_seconds=None, enabled=None) -> dict
def delete_source(source_id) -> dict                   # also deletes its documents
def sync(source_id) -> dict                            # THE function; returns last_result
async def start_scheduler() -> None                    # asyncio loop, floor 60s, per-source interval
```

`sync()` is the whole feature. The loop:

1. `pages = provider.list_pages(space)`.
2. For each page: `document_id = source_document_id(...)`. If the stored `version` equals the remote
   `version` **and** a manifest exists → `pages_skipped += 1`, continue. **Do not fetch the body.**
3. Otherwise `fetch_page` → `html_to_md` → `upload_text(md, f"{slug(title)}.md", document_id, title)`.
   If it comes back `already_ingested=True` (same bytes, version bumped for an unrelated reason) →
   skip too, and log that you did.
4. `ingest(document_id, domain=source.domain)` — synchronously inside the sync worker. The existing
   pipeline does the rest: the enrichment cache means unchanged units cost **zero** Claude calls, and
   `reconcile()` upserts only units whose `content_hash` moved and deletes vanished slots.
5. Read the counts back for the result. `reconcile()` already logs `+n ~n -n =n`; return
   `units_upserted`/`units_deleted`/`changed_unit_ids` per page so the UI — and `POST /api/impact` —
   can consume the delta.
6. Persist to `data/sources/{source_id}.json`: page map (`page_id → {document_id, version, checksum,
   title, url}`), `last_result`, and `history` capped at the last 10 syncs. `status` goes
   `syncing` → `idle`/`error`; the route returns immediately and the UI polls `GET /api/sources/{id}`,
   exactly like the ingest stepper polls status.
7. A page that has vanished from the space → delete its document via `delete_document()` and report it.

Scheduler: one `asyncio` task, ticking every 30 s, running any enabled source whose
`last_synced_at + refresh_seconds` has passed, dispatching `sync()` through
`anyio.to_thread.run_sync` (it is blocking and calls the models). Guard with a per-source lock so a
manual sync and a scheduled one never overlap. Never let an exception kill the loop — log and continue.

### `backend/routes/sources.py`

Six handlers per §5.4. `POST` with `kind:"github"` → `raise HTTPException(501, "GitHub source is not
implemented in this build")`. `POST /{id}/sync` queues via `BackgroundTasks` and returns
`{"source_id", "stage": "queued"}` — same pattern as `documents/{id}/ingest`, so the frontend polling
code is the one you already have.

### `frontend/src/tabs/SourcesTab.jsx`

Three parts, in this order of importance:

1. **Add source** — kind (Confluence / GitHub-disabled), space key, label, domain, refresh interval
   (dropdown: manual, 1 min, 5 min, 15 min). GitHub is rendered as a card with a *planned* badge and a
   disabled button; if someone clicks it anyway, show the 501 `detail` verbatim.
2. **Source list** — per source: space, page count, `last_synced_at`, interval, status dot, and a
   **Refresh now** button. Reuse `IngestStepper`'s polling idiom while `status === "syncing"`.
3. **Last sync result** — the money panel: `pages seen / changed / skipped`, `units upserted /
   deleted`, and an expandable per-page list showing `v4 → v5` and the changed unit ids. Add a
   **"Run impact analysis"** action next to a changed page that jumps to the Impact tab with
   `base_document_id` prefilled and the changed unit ids in hand. That is the north-star flow from
   design doc §19 in two clicks.

### `frontend/src/tabs/ImpactTab.jsx`

Clone `ValidateTab`'s layout so the two read as siblings: two document pickers labelled **Changed
policy (base)** and **Design / product KB (target)**, a run button, the amber `notes` banner, a summary
strip (`impacted / unclear / no_change`), and rows expanding to dual citations with `required_change`
called out as the actionable line. Guard against picking the same document twice.

**CP2 gate (T+4:00):** add a Confluence space → pages become a KB → edit one page → **Refresh now** →
the result panel shows 1 changed page, a handful of upserted units, and everything else skipped. The
Impact tab runs over two real documents and renders rows. Merge to `main`.

---

## P3 · T+4:00–5:00 — demo data, then freeze

1. Pre-sync the Confluence space so the demo starts from a populated state, then **make the page edit
   in Confluence before the demo** and leave the refresh un-run — that click is your headline beat.
2. Keep the fixture provider one env var away (`SKE_SOURCE_PROVIDER=fixture`). If the connector is slow
   or unauthenticated on stage, you switch and keep the story; the delta is still real.
3. Check the failure paths render: an unreachable connector must leave `status:"error"` with a readable
   message, not a spinner.
4. **Freeze at T+5:00.**

---

## P4 · T+5:00–6:00 — rehearsal

You narrate demo beats 1 and 2: Confluence → knowledge base, page edit → *"one page, three
paragraphs"*, then straight into impact analysis. Two full run-throughs with the same clicks in the
same order. Time the impact call — if it runs past ~25 s, drop `max_units` for the demo rather than
talking over a spinner.

---

## Definition of done

- [ ] `POST /api/impact` returns the §5.3 shape with dual citations, honest `unclear` rows, and `notes`
- [ ] `analyze_impact` MCP tool works from Claude Desktop
- [ ] A Confluence space becomes one document per page, each with a stable `document_id`
- [ ] A second sync fetches and re-ingests **only** changed pages; skipped counts are reported
- [ ] Unit-level diff is visible: `units_upserted` / `units_deleted` per page, changed unit ids listed
- [ ] `refresh_seconds` honoured by the scheduler, with a manual **Refresh now** as the demo path
- [ ] Deleting a source removes its documents and their vectors
- [ ] GitHub is visibly planned-only and returns 501 — no fake success anywhere
- [ ] Impact and Sources tabs handle empty, loading and error states

## Your risks

| Risk | Mitigation |
|---|---|
| **Stable id missed** → every edit becomes a new document | `sources/ids.py` is the only place ids are made; assert in `sync()` that the id already present in the page map is reused, and log it |
| Confluence MCP connector unauthenticated or slow on stage | fixture provider behind one env var, decided at CP1, not at T+5:30 |
| Storage-format HTML converts to mush, so every unit looks changed | convert once, eyeball one page's markdown at T+2:30 before wiring the loop; `content_hash` is whitespace-normalised, so only real text changes count |
| Scheduler and a manual sync collide | per-source `asyncio.Lock`, `status:"syncing"` short-circuits a second run |
| Impact call runs long enough to look hung | `max_units` cap, 4 workers, per-row failure isolation, and the timing chip on screen |
| A vanished page leaves orphan vectors | pages absent from `list_pages` are deleted through `delete_document()` and reported in the result |
