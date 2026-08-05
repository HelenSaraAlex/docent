# Demo Script — Semantic Knowledge Engine

**Target: 6:00 of content, 2:00 of buffer.** M4 drives the clicker throughout.
Narration is split per integration contract §12: M2 the ingest story, M3 query /
validation / MCP, M1 the skill story.

---

## Pre-flight checklist — run this physically at 16:30–16:50

Do not read this list at 16:55. Run it after the second rehearsal, tick every box,
then hands off keyboards at 16:50.

- [ ] Backend up: `uvicorn backend.app:app --port 8000` — `GET /api/health` shows all
      **five** names in `mounted` and `failed` is `{}` (read `mounted`, not `routers`:
      the `routers` array doesn't include mounted-router paths on current FastAPI)
- [ ] If anyone ran `scripts/make_fixtures.py` or `scripts/smoke_store.py` *after* the
      backend started, **restart uvicorn** — a running Chroma client does not see index
      writes made by another process, and queries come back "Not found"
- [ ] Frontend up in **live** mode: `npm run dev:live` (top amber mock banner is
      **absent** — if you can see it, you are in mock mode)
- [ ] Second browser tab already running `npm run dev` (mock mode) as the fallback —
      loaded, clicked once, left on Tab 1
- [ ] Demo corpus pre-ingested, every status `done` (confirm with M2): the big spec
      doc, the payments policy, the compliance checklist
- [ ] `GET /api/documents` shows the checklist carrying
      `relationships: [{type:"validates", target_document_id:"<policy id>"}]` — this is
      what makes Tab 4 preselect the pair with no fumbling
- [ ] The one live-upload PDF (5–15 pages) on the desktop, ingests in **under 30s**
- [ ] At least one skill already published, plus the `change-impact-analysis`
      capability skill, so Tab 3 is not a one-row grid
- [ ] Every demo question typed once already, so caches are warm and latency is at its
      minimum
- [ ] Claude Desktop open, MCP server connected, all six tools listed, prompts in a
      scratch file ready to paste
- [ ] `data/` backed up: `tar -czf /tmp/data_backup.tgz data/` (M2)
- [ ] Browser zoom set for the projector (1280×800), no devtools console open,
      notifications silenced, terminal font size up
- [ ] 16:50 — hands off keyboards

---

## Run of show

| Time | Speaks | On screen | Exact click | Line to say |
|---|---|---|---|---|
| **0:00** | M4 | Tab 1, nothing selected | — | "Every RAG system redoes the same semantic work on every single question, and locks what it learns inside one app's index. We do that work once, at ingestion, and emit two durable artifacts instead." |
| **0:30** | M2 | Tab 1 · Document | Drop the small live-upload PDF onto the dropzone | "Extract, structure, segment, enrich, embed, store. Five stages, and you can watch them." |
| **0:50** | M2 | Ingest stepper walking the stages | *(nothing — let it run)* | "Every unit is typed and summarised by Claude as it lands: definitions, procedures, validation rules, warnings. That's the expensive part, and it happens exactly once." |
| **1:20** | M2 | Stepper hits **Ready**, unit count chip fills, type-count chips appear | — | "148 units, 41 of them validation rules. The document now knows what kind of thing each of its parts is." |
| **1:30** | M3 | Tab 1 · Ask | Type the prepared question, Cmd+Enter | "Ask it something specific." |
| **1:50** | M3 | Answer with `[n]` markers, retrieved sections on the right | Click a `[2]` marker | "That citation is a pointer, not decoration — it lands on the exact unit, typed, with its section path and page. And on the right is every unit the model was allowed to see. Nothing else was in context." |
| **2:10** | M3 | Content-type chips | Toggle **ValidationRule**, re-ask | "Same question, retrieval restricted to validation rules. Sharper answer, fewer units. That's typed retrieval — you can't do this with 512-token windows." |
| **2:25** | M3 | Token + timing chips | Point at the chips | "Full token accounting on every call. This is what it costs." |
| **2:35** | M3 | Tab 1 · Ask | Ask the absurd question | **"Not found in the provided document."** — "It refuses. **Do not skip this beat**: the refusal is what makes every other citation believable." |
| **3:00** | M1 | Tab 2 · Generate Skill (big pre-ingested doc preselected) | Click **Generate** | "RAG answers one question. A skill teaches the model the whole domain." |
| **3:15** | M1 | Spinner: "Distilling N units across M sections…" | — | "Map–reduce over the section tree: one pass per section extracting concepts, terminology, rules, procedures, examples and pitfalls, then one reduce into a single brief." |
| **3:35** | M1 | Rendered SKILL.md | Click **Raw** | "There's the YAML frontmatter, the fixed section order, and every rule still carrying its section-path citation. This is a real, loadable Claude skill." |
| **3:55** | M1 | — | Click **Publish to registry**, then **View in registry** | "Second durable artifact. Compiled once, reusable by any agent." |
| **4:05** | M1 | Tab 3 · Registry | — | "Two skill types, two badges: **knowledge** skills compiled from documents, and **capability** skills — reusable workflows over these same tools. Workflows are assets too." |
| **4:25** | M1 | Registry card → drawer | Click the skill, click **Load skill** | "Search, load, copy. That's the whole distribution story." |
| **4:45** | M3 | Tab 4 · Validate, pair already preselected | Click **Validate** | "Now the query pipeline run in reverse, across two documents. We take the rules out of the compliance checklist and check the payments policy against every one of them." |
| **5:05** | M3 | Summary strip + rows, violations first | Expand the top violation | "Rule on the left, evidence on the right, both cited. This one fails: the checklist demands a beneficiary address above 10,000 EUR; the policy explicitly makes it optional." |
| **5:20** | M3 | An `unclear` row | Point at it | "And where the policy simply says nothing, we report **unclear** — never a violation. Absence of evidence is not a failure. That's what keeps this report a usable worklist instead of a wall of false positives." |
| **5:30** | M3 | Claude Desktop | Paste: *"Compress document `<id>` and tell me what's in it."* then *"Generate a skill for domain `<x>`"* then *"Take the rules from `<checklist>` and check `<policy>` against them."* | "Same service layer, second adapter. REST and MCP physically cannot drift — the MCP tools have no logic of their own." |
| **6:00** | M4 | Tab 1 | — | "Compile once, reuse everywhere: a typed semantic index and a portable skill from the same source document. Next step is change-impact analysis across two knowledge bases — which is already seeded in the registry as a capability skill, and which we'd keep human-in-the-loop." |

---

## Prepared inputs — fill these in at 15:00 and do not improvise on stage

| Slot | Value |
|---|---|
| Live-upload PDF | `______________________` (5–15 pages, ingests < 30s) |
| Big pre-ingested doc | `______________________` (document_id `__________`) |
| Demo question | "What are the validation rules for `__________`?" |
| Filtered re-ask | same question, **ValidationRule** chip on |
| Absurd question | "`____________________________`" (must share no vocabulary with the doc) |
| Skill domain | `______________________` |
| Checklist (rules) doc id | `__________` |
| Policy (checked) doc id | `__________` |
| Registry search term | `__________` |

---

## If something breaks

| Failure | Recovery, in order |
|---|---|
| A tab shows a red error box | Read the message aloud — it's the backend's `detail`. Switch to the mock tab and continue the same beat. |
| Backend died | Switch to the mock browser tab. Every beat still works; say "running against recorded responses" once and move on. |
| Live upload stalls mid-stepper | The bar and stage name tell you where. Don't debug — switch to the pre-ingested doc and keep talking. |
| Query is slow (>6s) | Keep narrating the retrieved-sections panel while it lands; it's on screen already. |
| Skill generation hangs | Cut to the pre-published skill in Tab 3 and tell the story from there. |
| Claude Desktop misbehaves | Show the saved tool transcripts in `data/fixtures/mcp/*.json` (M3). |
| Amber "degraded ranking" chip appears | Say it: "the cross-encoder is off, we're on cosine ordering" — it's a deliberate, labelled fallback. |

## If we're over time

Cut in this order. **Never** cut beats 4 (the refusal), 5 (skill generation) or the
MCP close.

1. Beat at 4:05–4:45 — Tab 3 registry browse (mention it, don't click it)
2. The filtered re-ask at 2:10
3. The `unclear` row callout at 5:20
