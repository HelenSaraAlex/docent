# Demo Script — Semantic Knowledge Engine

**Target: 6:00 of content, 2:00 of buffer.** M4 drives the clicker throughout.
Narration is split per integration contract §12: M2 the ingest story, M3 query /
validation / MCP, M1 the skill story.

---

## Pre-flight checklist — run this physically at 16:30–16:50

Do not read this list at 16:55. Run it after the second rehearsal, tick every box,
then hands off keyboards at 16:50.

- [ ] Backend up: `uvicorn backend.app:app --port 8000` — `GET /api/health` shows all
      **seven** names in `mounted` (`documents, query, validation, skills, registry,
      impact, sources`) and `failed` is `{}` (read `mounted`, not `routers`: the
      `routers` array doesn't include mounted-router paths on current FastAPI)
- [ ] `python scripts/smoke_p2.py` green — it proves the whole phase-2 chain (7 pages in,
      1 changed / 6 skipped on refresh, +3 −1 units, impact rows with dual citations,
      CRUD round trip, two role profiles with different tool sets). Run it **without**
      `--offline` here: `--offline` deliberately runs in a throwaway data dir with a
      stub embedder, so it proves the wiring, not the demo machine
- [ ] Source mode decided **and written down**: live Confluence needs
      `CONFLUENCE_BASE_URL` / `CONFLUENCE_EMAIL` / `CONFLUENCE_API_TOKEN` in `.env`
      (type the space **key**, e.g. `PAY` — the provider resolves the numeric id).
      Fixture mode needs exactly one line, `SKE_SOURCE_PROVIDER=fixture`, in `.env`.
      Check it took effect: add a source and watch the status dot go green, not red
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
- [ ] Claude Desktop open with **both** profiles connected — `docent-dev` and
      `docent-product`. The dev profile lists the write tools and `skill_swift_mt103`;
      the product profile lists neither. Prompts in a scratch file ready to paste
- [ ] `claude_desktop_config.json` open in a second window (someone always asks how the
      profiles differ — show it, don't describe it)
- [ ] Sources tab: the demo space **already synced once** and the delta **not yet run** —
      that click is the headline beat. Verify: the source card reads
      `last synced` with a green dot, and `last sync: 7 pages seen, 7 changed`
- [ ] Registry: 2–3 skills with **different audiences** so the role selector visibly
      changes the grid (`swift-mt103` → developer, `leave-policy` → product + compliance,
      `change-impact-analysis` → all)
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
| **6:00** | M4 | Tab 1 | — | "Compile once, reuse everywhere: a typed semantic index and a portable skill from the same source document. Phase 2 takes it further — the registry becomes writable, a Confluence space becomes a knowledge base that refreshes only what changed, and change-impact analysis stops being a documented workflow and becomes a tool." *(then run the phase-2 block below)* |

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


---

# Phase 2 block — +4:00 of content

Runs straight on from the 6:00 close. **B narrates beats 1–2, A narrates beats 3–4.**

## Re-arming between rehearsals — do this, or rehearsal 2 has no delta

The fixture snapshot is derived from whether this source has ever completed a clean
sync, not from an in-process counter, so a backend restart can no longer rewind the
story mid-demo. But a rehearsal *consumes* the delta: once the space is at v5, another
Refresh correctly reports `0 changed`.

**The only re-arm to use on stage day: delete the source card, then add it again.**
Adding it re-syncs the "before" space (7 pages, 7 changed) and the next **Refresh now**
is the beat. It is the demo flow itself, so it doubles as a rehearsal.

`SKE_FIXTURE_GEN=0` exists as an escape hatch but is **not** a one-click re-arm, and it
will embarrass you if you reach for it live: it rewinds the *content*, so the sync you
trigger while it is set shows `1 changed, v5 → v4` on the card — the story backwards —
and only the sync *after* you unset it is the real beat. If you must use it: set it,
Refresh once (that is the rewind, not the beat), unset it, Refresh again. `.env` is
re-read on change, so no restart is needed either way.

Against a **live** Confluence there is nothing to re-arm — edit the page again.

## Run of show

| Time | Speaks | On screen | Exact click | Line to say |
|---|---|---|---|---|
| **+0:00** | B | Tab 6 · Sources, the pre-synced space showing 7 pages | — | "This knowledge base isn't a file someone uploaded. It's a Confluence space. Seven pages, seven documents, one document per page — and each page keeps the same document id forever, which is the detail the next thirty seconds depend on." |
| **+0:20** | B | The Confluence page open in a second tab (or already edited) | — | "Before we started, somebody edited one page: beneficiary address went from optional to mandatory above ten thousand euros." |
| **+0:35** | B | Tab 6, source card | Click **Refresh now** | "Watch the numbers, not the spinner." |
| **+0:50** | B | Last-sync panel fills | Point at the counters | **"Seven pages seen, one changed, six skipped. Three units upserted, one deleted."** — "We re-read one page and re-embedded three paragraphs. Not the space. The other six pages never even had their bodies fetched — the version numbers matched, so we skipped them before spending a network call, let alone a Claude call." |
| **+1:05** | B | Expand the changed page row | Click **Show 1 changed page** | "v4 to v5, and the three unit ids whose content actually moved. Unit ids are structural, so the same paragraph keeps its identity across versions — that's why this is a diff and not a re-import." |
| **+1:20** | B | Same row | Click **Run impact analysis →** | "And those three ids are the input to the next question." |
| **+1:30** | B | Tab 5 · Impact, base prefilled, target = the product/design KB | Click **Run** | "Not 'is this compliant' — *what has to change*. The changed policy on the left, the design KB on the right." |
| **+1:50** | B | Rows land, `impacted` first | Expand the top `impacted` row | "Required change, in imperative English, with the policy clause and the design section both cited. That's a ticket, not a search result." |
| **+2:10** | B | An `unclear` row | Point at it | "Where the design says nothing, we report **unclear** — never *no change*. Absence of evidence is not absence of impact, and the service enforces that, it doesn't just ask the model nicely." |
| **+2:25** | B | Amber `notes` banner | Point at it | "And every degradation is on screen: this run was a full scan because we had no prior version, and it says so." |
| **+2:35** | A | Tab 3 · Registry | Click the `change-impact-analysis` card | "Phase 1 shipped this workflow as a capability skill — a written procedure. It now lists `analyze_impact` in `requires_tools`. The skill describes a tool that exists." |
| **+2:50** | A | Registry header | Click **+ New capability skill**, fill it, **Create** | "The registry is writable. Author a capability skill in the UI, pick who sees it." |
| **+3:05** | A | New card in the grid | Click it, **Edit**, change the description, **Save changes** | "Version chip goes to 2. One write path behind the UI, the REST API and the MCP write tools, so create and edit can't drift apart." |
| **+3:20** | A | Drawer | Click **Delete…**, then **Confirm delete** | "And delete, with an inline two-step confirm. The registry is a working catalogue, not a seeded folder." |
| **+3:35** | A | Registry header · role selector | Switch `all` → `product` | "One metadata field — `audience` — filters the REST list, the UI and the tool surface from one shared rule. The developer's MQ skill is gone from this grid." |
| **+3:50** | A | Claude Desktop, both profiles side by side | Expand the tool list on `docent-dev`, then on `docent-product` | "Same engine, same code, two profiles. Dev sees the code-domain skill and the write tools. Product sees neither. **Say it out loud: this is scoping, not security** — anyone who can edit the config can change the role. But `audience` is exactly the shape an ACL takes, so the upgrade path is authentication at the edge, not a data migration." |
| **+4:00** | A | Tab 6, GitHub card marked *planned* | Point at it | "Same source contract, a different provider. Not built — and the endpoint returns 501 rather than pretending. That's the roadmap." |

## If something breaks (phase 2)

| Failure | Recovery, in order |
|---|---|
| Live Confluence is slow, rate-limited or unauthenticated | The source card goes `status: error` with the real message. Say it, then set `SKE_SOURCE_PROVIDER=fixture` in `.env`, restart uvicorn, and re-add the source. The delta is still real — versions move and the unit diff genuinely fires. Decide this **before** you go on, not on stage. |
| Refresh shows `0 changed` | The delta was already consumed by a rehearsal. **Delete the source card and add it again** — the next **Refresh now** is the beat. Do not reach for `SKE_FIXTURE_GEN` live; see "Re-arming" above for why. |
| Refresh shows a `failed` counter and an amber banner | That is the honest path working — a page failed to ingest and it says so instead of reporting a clean sync. Read the message, then fall back to the pre-synced state. |
| Impact call runs past ~25s | Drop `max_units` to 5 and re-run rather than talking over a spinner. Timing chip is on screen; use it. |
| Impact returns zero rows | Check the notes banner — it will say why. If the base document has no typed units the service now assesses all of them and declares it, so zero rows means the document is genuinely empty. |
| A Claude Desktop profile lists no `skill_*` tools | Its role has no skills with a matching `audience`. Switch to the dev profile and tell the story from there; do not edit metadata live. |
| Skill create/edit returns a red box | It's the backend's `detail`, verbatim. Read it aloud — 409 means the domain exists, 400 on a knowledge skill means the markdown is generated and read-only. Both are the design, not a bug. |

## If we're over time (phase 2)

Cut in this order. **Never** cut the refresh-delta counters (+0:50), the impact rows
(+1:50) or the two Claude Desktop profiles (+3:50) — those three are the phase-2 story.

1. The GitHub roadmap card (+4:00) — one sentence, no click
2. The role selector in the UI (+3:35) — the Desktop profiles already make the point
3. The capability-skill edit (+3:05) — create and delete are enough to prove CRUD
4. The `notes` banner callout (+2:25)
