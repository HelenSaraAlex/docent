# TODO — Semantic Knowledge Engine

Status as of **2026-08-04**, after a full end-to-end integration pass: the real backend
was booted and every endpoint exercised, the built frontend was driven against it in a
browser, and all six MCP tools were called over stdio.

Two things were faked during that pass, because this environment's egress proxy blocks
them — **not** because of anything in the code: the MiniLM embedding model
(`huggingface.co`) and the Anthropic API. A deterministic hash embedder and canned
Claude responses stood in, so every response *shape* below was produced by the real
service code, but answer/summary/skill **quality** has only been proven on the team's own
machines. Anything marked ⚠️ needs a run with real models before you trust it on stage.

---

## 1 · What works today

### Ingestion — the write path (M2 + M1's parser)

| Capability | Verified |
|---|---|
| Upload PDF / Markdown, sha256 → `document_id`, `.meta.json` written | ✅ real 4-page PDF |
| Same-bytes re-upload is a no-op (`already_ingested: true`) | ✅ |
| PDF → blocks → section tree → semantic units, clause numbers driving the hierarchy (`3 > 3.2 > 3.2.1`) | ✅ 40 units, 34 sections |
| Running header/footer stripping, repeated-content dedup (`#2` branches) | ✅ |
| Markdown extractor | ⚠️ code present, not exercised here |
| Enrichment: batched Claude classify + summarise + keywords, cached by `content_hash`, concurrent, never raises | ⚠️ needs a real key |
| `ENRICH_ENABLED=false` heuristic classifier fallback | ✅ produced 6 content types over a real PDF |
| Embedding (heading + summary + content), normalised, model loaded once at startup | ⚠️ faked here |
| ChromaDB `semantic_units` collection, §6.1 metadata, `score = 1 - distance` | ✅ scores in 0–1 |
| Re-ingest reconcile diff (insert/update/delete, unchanged slots untouched) | ⚠️ code present, not exercised |
| Live staged progress in `data/status/{id}.json` through all 8 stages | ✅ |
| `DELETE` removes vectors, manifest, upload and status with no orphans | ✅ 40 units removed, follow-up query returns nothing |

### Retrieval — the read path (M3)

| Capability | Verified |
|---|---|
| `POST /query`: embed → search(30) → rerank → grounded cited answer | ✅ §8.2 shape exact |
| Typed retrieval — `filters.content_type` narrows results | ✅ all 5 hits were ValidationRule |
| Cross-encoder rerank, with a cosine fallback flagged `timing_ms.degraded` | ✅ degraded chip rendered |
| Citation selection from `[n]` markers, refusal ⇒ `citations: []` | ✅ |
| `"Not found in the provided document."` refusal path | ⚠️ shape verified; the refusal itself is the model's call, so it needs a real key |
| Per-request token accounting and stage timings | ✅ |
| `POST /validate`: rules from doc A judged against doc B, dual citations, `unclear` never inflated to a violation, sorted violation → unclear → compliant | ✅ 13 rows, §8.3 shape exact |
| Direction: `rules_document_id` = checklist, `checked_document_id` = policy | ✅ `bbb222 → aaa111` |

### Compilation & distribution (M1)

| Capability | Verified |
|---|---|
| `POST /skills/generate`: map-reduce over the section tree → SKILL.md with YAML frontmatter | ✅ |
| Deterministic fallback when the LLM reduce fails, reported via `stats.notes` | ✅ fired and now surfaces in the UI |
| `POST /skills/publish` with §8.4 metadata precedence, version bump on republish | ✅ v3 → v4 on disk |
| `GET /registry/skills` with read-time `stale` computation | ✅ |
| `GET /registry/search?q=` keyword scoring (3× name, 2× tag, 1× text) | ✅ `swift` → score 6 |
| `GET /registry/skills/{domain}` for both knowledge and capability skills | ✅ capability loads by domain |
| `change-impact-analysis` capability skill seeded | ✅ |

### Agent surface (M3)

All six MCP tools live over stdio with real JSON schemas and 196–388-character
descriptions: `query_document`, `compress_document`, `validate_document`,
`generate_skill`, `search_registry`, `load_skill`. ✅ `compress_document` returns a
projection (9 keys, 21 section stubs), not the whole manifest.

### UI (M4)

Four tabs, live on the real API, with mock mode still working as a fallback:
uploader + drag-drop + picker, 8-stage ingest stepper, question box with `top_k` and
content-type chips, clickable `[n]` citations that scroll to and flash the source unit,
retrieved-sections panel with badges/scores/verbatim text, token + timing + degraded
chips, SKILL.md Raw/Rendered preview, publish → registry cross-tab flow, registry grid
with knowledge/capability badges and stale badges, drawer with Load + copy, and the
validation report with dual citations in a left/right split. Empty, loading and error
states on every tab; the refusal is treated as a feature, not an error. ✅

---

## 2 · Fixed during this pass (frontend)

| # | Issue | Fix |
|---|---|---|
| 1 | `/skills/generate` returns `stats.notes` for degraded conditions (e.g. *"skill assembled deterministically (no LLM reduce)"*). The UI dropped it, so a degraded skill looked clean. | Amber banner above the preview, same convention as §8.3's `notes`. |
| 2 | The `max rules` input accepted up to 60; the route validates `Field(le=20)`, so 21+ could only ever 422. | Input capped and value clamped to 20 on entry and on submit. |
| 3 | FastAPI's own 422s return `detail` as an *array* of objects, not a string — the UI rendered `[object Object]`. | `detailToMessage()` flattens `loc`/`msg` pairs into readable text; string `detail` still passes through verbatim. |
| 4 | The parser (correctly) lets clause numbers beat font size, so a numbered body paragraph becomes a heading — 14 of 40 units on the test PDF had headings over 60 characters, which stretched the cards. | Headings and breadcrumbs clamp to 2 lines with the full text on hover. |
| 5 | `registry_skills.json`'s capability row used `domain: "workflows"`; the real `metadata.json` uses `change-impact-analysis`. | Fixture aligned to the real file. **M1: re-snapshot `data/fixtures/api/registry_skills.json` from `frontend/src/fixtures/`.** |
| 6 | README and the pre-flight checklist said "`/api/health` lists all five routers" — see issue A below. | Both now point at the `mounted` array. |

Verified as **not** broken, so nobody needs to spend time on them: all 15 files in
`data/fixtures/api/` are byte-identical to `frontend/src/fixtures/`; `/query`'s nested
`filters.content_type`; `/validate`'s direction; `/skills/publish` metadata precedence
and version bump; delete leaves no orphan vectors; the capability skill loads by domain.

---

## 3 · P0 — before the demo

- [ ] **Full run with real models and a real API key.** Everything above marked ⚠️.
      Specifically: enrichment quality, answer quality, the refusal on an absurd
      question, and skill-generation quality (make sure `stats.notes` is *absent* — if
      the amber banner appears on stage, the reduce call is failing).
- [ ] **Restart the backend after any `make_fixtures.py` / `smoke_store.py` run.** A
      running Chroma client does not see index writes made by another process — queries
      come back "Not found" and the failure looks like a retrieval bug. (In the
      pre-flight checklist.)
- [ ] **Pre-ingest the demo corpus** and confirm every status is `done`; hold back one
      small PDF (5–15 pages, < 30s) for the live upload beat. (M2)
- [ ] **Declare the `validates` relationship on the checklist** when ingesting the real
      pair, so Tab 4 preselects without a fumble. Today this is only settable through
      the ingest API body — the uploader UI always sends `[]`, so use M2's script.
      See P1 item below. (M2)
- [ ] **Publish 2–3 skills** so Tab 3 isn't a one-row grid. (M1)
- [ ] **Fill in the prepared-inputs table** in `DEMO_SCRIPT.md` — exact PDF, document
      ids, the demo question, the absurd question, the search term. (M4, 15:00)
- [ ] **Two timed rehearsals**, then physically run the pre-flight at 16:30. (all)
- [ ] `pip`-warm `tiktoken`'s `cl100k_base` encoding on the demo machine — it downloads
      on first use and silently degrades to `len // 4` if the network is unavailable.
- [ ] Back up `data/` (`tar -czf /tmp/data_backup.tgz data/`). (M2)
- [ ] Put `frontend/` on the `m4-frontend` branch and merge properly, per contract §2.

## 4 · P1 — should fix, in priority order

- [ ] **A · `/api/health`'s `routers` array is misleading.** On the FastAPI version in
      use, included-router paths are absent from `app.routes` at that point, so
      `routers` only shows `/api/health` and the docs paths. `mounted` and `failed` are
      correct. Either build the list from each imported module's `router.routes` or drop
      `routers` entirely — right now it reads like four routers failed. **(M2)**
- [ ] **B · Check heading detection on the *real* demo PDF.** On the synthetic test PDF,
      mean units-per-section is **1.18** — below the < 1.2 threshold M1's own plan calls
      an over-firing signal — and that guard doesn't appear to log a warning. Sentence-
      length headings are clamped in the UI now, but shorter headings read far better in
      a citation. **(M1)**
- [ ] **C · Let the uploader declare a relationship.** Tab 1 posts
      `relationships: []`, so a document ingested through the UI can never preselect the
      Tab 4 pair. Add an optional "this document validates → *<doc>*" select to the
      upload panel. **(M4)**
- [ ] **D · Section-tree viewer.** `GET /documents/{id}/sections` is live and
      `api.sections()` is already wired, but nothing renders it. Cut-line #6, and a nice
      30-minute win for "look at the structure we extracted". **(M4)**
- [ ] **E · Delete-document control.** `api.remove()` is wired with no button. Cut-line
      #6, but it makes the re-ingest/reconcile story demoable. **(M4)**
- [ ] **F · Exercise the reconcile diff.** Re-ingest an edited PDF, confirm the
      `+/~/-` log line and that the stale badge flips in Tab 3. Both are real
      differentiators and neither has been run end to end. **(M2 + M1)**
- [ ] **G · Save the MCP tool transcripts** for all six tools into
      `data/fixtures/mcp/*.json` (three are there; `generate_skill`, `search_registry`
      and `load_skill` are missing) as demo insurance. **(M3)**
- [ ] **H · Exercise the Markdown extractor** at least once — it's the fast smoke-test
      path and it has not been run. **(M1)**

## 5 · P2 — after the hackathon

- [ ] §19 change-impact analysis as a real service, not just a seeded capability skill
- [ ] Semantic registry search (cut-line #2 — keyword-only today)
- [ ] DOCX and HTML extractors
- [ ] Auth, rate limiting, multi-tenancy; CORS is fully open
- [ ] A test suite — `data/fixtures/api/*.json` plus mock mode is the only contract check
- [ ] Traceability graph and Confluence sync (out of scope for this build)
- [ ] Streaming answers; today the query waits for the whole completion
- [ ] Embed only *changed* units on re-ingest (the reconcile optimisation M2 deferred)
- [ ] Persist enrichment cache warm-up across machines, so the first ingest on a fresh
      clone isn't the slow one

## 6 · Known limitations to state honestly on stage

- Validation is advisory and human-in-the-loop; absence of evidence is `unclear`, never
  a violation.
- PDF-first. Heading inference is heuristic — a badly typeset document gives a shallower
  tree.
- `max_rules` is capped at 20 and skill generation at ~12 map calls, to keep latency
  demo-shaped.
- No auth, no tests, prototype.
