# Member A — Skill CRUD · Skills-as-Tools · Role Segregation

**Read `10_INT_2.MD` first.** You drive the T+0:00 integration commit; B watches and reviews.
Your vertical is the registry and everything that surfaces skills to a human or an agent.

**You own:** `registry/**`, `backend/services/{skill_service,registry_service}.py`,
`backend/routes/{registry,skills}.py`, `mcp_server/tools/{skills_dyn,registry_write}.py`,
`mcp_server/roles.py`, `frontend/src/tabs/RegistryTab.jsx`,
`frontend/src/components/SkillEditor.jsx`, `frontend/src/fixtures/registry_*.json`,
the Claude Desktop section of `README.md`.

**You must not edit after T+0:30:** `backend/app.py`, `mcp_server/server.py`,
`mcp_server/tools/core.py`, `frontend/src/{App.jsx,api.js,constants.js}`,
`backend/services/ingestion_service.py` (B's), anything under `parser/`, `llm/`, `embeddings/`,
`vector_store/`, `backend/models/`.

**Your three deliverables, in the order they unblock other things:**
1. CRUD on capability skills + delete on knowledge skills (backend first, so the UI has something real).
2. Every published skill exposed as a Claude Desktop tool.
3. Role segregation — one metadata field, three filters, two Desktop profiles.

---

## P0 · T+0:00–0:30 — the integration commit (you drive)

Work through `10_INT_2.MD` §3 top to bottom with B beside you. The two steps that are yours to get
exactly right:

- **Move the six existing MCP tools into `mcp_server/tools/core.py` verbatim.** Copy, do not retype,
  and do not "improve" a description — those strings are the agent's documentation and M3 tuned them.
  `server.py` keeps only the aggregator loop, `list_tools`, `call_tool`, `_text` and `main`.
  `list_tools()` must return static `TOOLS` **plus** whatever each module's optional
  `dynamic_tools()` returns, because that hook is how your per-skill tools appear later without
  touching this file again.
- **Add both verticals' methods to `api.js` now**, including B's, then never open it again:

  ```js
  // --- phase 2: registry write (A) ---
  createSkill: (body) => call("/registry/skills", { method: "POST", body, mock: createMock }),
  updateSkill: (domain, body) => call(`/registry/skills/${domain}`, { method: "PUT", body, mock: updateMock }),
  deleteSkill: (domain) => call(`/registry/skills/${domain}`, { method: "DELETE", mock: deleteSkillMock }),
  skills: (params) => call(`/registry/skills${qs(params)}`, { mock: skillsMock }),          // audience/type
  searchSkills: (q, audience) => call(`/registry/search${qs({ q, audience })}`, { mock: searchMock }),
  // --- phase 2: impact + sources (B) ---
  impact: (body) => call("/impact", { method: "POST", body, mock: impactMock, mockDelay: 2200 }),
  sources: () => call("/sources", { mock: sourcesMock }),
  createSource: (body) => call("/sources", { method: "POST", body, mock: sourceMock }),
  syncSource: (id) => call(`/sources/${id}/sync`, { method: "POST", mock: { source_id: id, stage: "queued" } }),
  patchSource: (id, body) => call(`/sources/${id}`, { method: "PATCH", body, mock: sourceMock }),
  deleteSource: (id) => call(`/sources/${id}`, { method: "DELETE", mock: { source_id: id, deleted: true, documents_removed: [] } }),
  ```

  Add a tiny `qs()` helper in the same commit (skip empty values) so nobody needs to edit `api.js`
  to add a query parameter later.

Push, announce **"phase-2 contracts frozen"**, then split.

---

## P1 · T+0:30–2:00 — CRUD backend (CP1 gate)

### `registry/store.py` — grow it, don't rewrite it

You already have `write_skill`, `read_skill`, `list_metadata`, `exists`, `delete_skill`, `slugify` and
the `knowledge`/`capability` folder split. Add:

```python
def update_skill(domain: str, skill_md: str | None, metadata_patch: dict) -> tuple[str, dict]:
    """Merge a patch into metadata.json, optionally replace SKILL.md, bump version. -> (path, metadata)

    Reads the existing metadata, applies only the caller's keys, sets updated_at, and lets
    write_skill() do the version bump — so create and edit share one code path and one
    versioning rule. Raises FileNotFoundError if the skill does not exist.
    """
```

Two things to be careful about, both of which will bite in the demo if you skip them:

- **`delete_skill` already removes `SKILL.md` + `metadata.json` and tries `rmdir`.** Make it return the
  skill's `type` too (the route reports it), and make it tolerant of a non-empty folder — a stray
  `.DS_Store` or an editor swap file must not turn a delete into a 500.
- **Path safety.** `slugify` already rejects `..`, `/` and `\`. Every new route runs the domain through
  it *before* touching the filesystem, including DELETE. A path-traversal delete on a laptop during a
  demo is a bad day.

### `backend/services/skill_service.py` — one new function

```python
def create_or_update(domain: str, body: dict, *, allow_create: bool) -> dict:
    """-> {path, metadata}. The single write path behind POST and PUT.

    Client-supplied keys: name, description, tags, audience, skill_md, requires_tools,
    operates_on. Always service-owned: type, domain, created_at, updated_at, version, and
    (for knowledge skills) source_document / source_checksum, which are re-read from the
    manifest and never taken from the client — same precedence rule as publish() (§8.4).
    """
```

Rules to enforce here, not in the route:

- capability skills: `source_document`/`source_checksum` stay `""`, so they are never stale.
- knowledge skills: reject a `skill_md` patch with `ValueError("regenerate instead of hand-editing a
  generated skill")` → the route turns that into 400. Description, tags and audience are editable.
- `audience`: normalise to a list of known values, drop unknowns, default `["all"]`, and if `"all"` is
  present it wins alone.
- POST on an existing domain → `ValueError` → 409 in the route. PUT on a missing domain →
  `FileNotFoundError` → 404.

### `backend/services/registry_service.py` — audience filtering

```python
def list_skills(audience: str | None = None, type: str | None = None) -> list[dict]
def search(q: str, top_k: int = 10, audience: str | None = None) -> list[dict]
def visible_to(meta: dict, audience: str | None) -> bool     # "all" in audience or audience in it
```

`visible_to` is the one function three surfaces share (REST, MCP, and your own UI filter). Write it
once here and import it from the MCP module — do not reimplement the rule.

### `backend/routes/registry.py` — four thin handlers

POST / PUT / DELETE per §5.2 plus the two query parameters on the existing GETs. Keep every body under
15 lines; map `ValueError`→400 (or 409 for "exists"), `FileNotFoundError`→404, and keep the
`{"detail": …}` convention. Pydantic bodies:

```python
class SkillCreate(BaseModel):
    domain: str; name: str; description: str; skill_md: str
    type: Literal["capability", "knowledge"] = "capability"
    tags: list[str] = []; audience: list[str] = ["all"]
    requires_tools: list[str] = []; operates_on: list[str] = []

class SkillPatch(BaseModel):
    name: str | None = None; description: str | None = None; skill_md: str | None = None
    tags: list[str] | None = None; audience: list[str] | None = None
    requires_tools: list[str] | None = None; operates_on: list[str] | None = None
```

**CP1 gate (T+2:00):** with the server running, `curl` a create → list → update → delete round trip and
see the folder appear, `version` go 1 → 2, and the folder disappear. Extend `scripts/smoke_m1.py` with
a fifth block that does exactly that (it already publishes and deletes a test skill, so you are adding
~15 lines). Merge to `main`.

---

## P2 · T+2:00–4:00 — skills as Claude Desktop tools + the UI

Do the MCP module **first**: it is the higher-value demo beat and it only depends on your own services.

### `mcp_server/roles.py`

```python
ROLE = os.getenv("SKE_ROLE", "all").strip().lower() or "all"
ALLOW_WRITE = os.getenv("SKE_ALLOW_WRITE", "0") == "1"
def audience_filter() -> str | None:   # None means "no filtering"
    return None if ROLE == "all" else ROLE
```

### `mcp_server/tools/skills_dyn.py`

```python
TOOLS = { "list_skills": {...} }          # static: catalogue with audience/type/stale/score

def dynamic_tools() -> dict[str, dict]:
    """One tool per published skill visible to this role. Rebuilt on every list_tools()
    call, so publishing a skill and reconnecting the client is enough to see it."""
```

Per-skill tool contract — get these details right or the tools are noise in the client:

- **Name:** `skill_` + the domain slug with `-` → `_` (MCP tool names must be identifier-safe), e.g.
  `skill_swift_mt103`. Cap at 64 chars.
- **Description:** the skill's own `description` (that is exactly what it is for — "load when…"),
  prefixed with `[knowledge]` or `[capability]` and suffixed with the concept count. This text is the
  only thing the model sees when deciding whether to call it.
- **Schema:** `{question?: string}`. No question → return the full `SKILL.md` (the "teach me the
  domain" path). With a question, for a **knowledge** skill whose `source_document` is still ingested,
  call `query_service.query(question, document_id=source_document)` and return the grounded, cited
  answer — the skill becomes a *scoped* retrieval tool, which is a much better demo than a text dump.
  For a **capability** skill, always return the markdown: it is a procedure, not a corpus.
- **Staleness is visible:** if `metadata.stale`, prepend
  `"(source document has changed since this skill was compiled)"` to the returned payload. An agent
  acting on stale rules with no warning is the failure mode this whole system exists to prevent.
- Never raise: a missing manifest or a dead API key returns `{"error": …}` like every other tool.

### `mcp_server/tools/registry_write.py`

`publish_capability_skill`, `update_skill`, `delete_skill` → your service functions. Guard the module
with `if not roles.ALLOW_WRITE: TOOLS = {}` so the product profile physically cannot mutate the
registry. Say that out loud in the demo — it is the cheapest possible authorisation story and it is
honest about what it is.

### `README.md` — the Claude Desktop section

Paste the two-profile `claude_desktop_config.json` from §6 with the absolute repo path, plus: restart
Claude Desktop after editing, where the logs are, and the one-line reason the two profiles show
different tools. Someone will ask on stage; the answer should be on screen.

### `frontend/src/components/SkillEditor.jsx` + `RegistryTab.jsx`

A drawer, not a page. Fields: domain (slug, disabled on edit), name, description, tags,
audience (multi-select over `AUDIENCES`), `skill_md` (a plain `<textarea>` — a markdown editor is not a
6-hour purchase), and Save / Delete. Then in `RegistryTab`:

- header: **+ New capability skill** button, plus a role selector (`all | developer | product |
  compliance`) that re-fetches with `audience`;
- each card: audience chip next to the existing type chip; **Edit** (capability only) and **Delete**
  (both) in the detail drawer;
- delete asks for confirmation **inline** (a second click on a red "Confirm delete" button) — never
  `window.confirm`, which blocks the tab and, in a demo, looks like a crash;
- after any write: re-fetch the list, keep the drawer open on the affected skill, and surface
  `detail` from a non-2xx response verbatim.

**CP2 gate (T+4:00):** in the browser, create a capability skill → it appears in the grid with its
audience chip → edit it → version chip goes to 2 → delete it → gone. In Claude Desktop, the dev
profile lists `skill_*` tools and the write tools; the product profile lists fewer. Merge to `main`.

---

## P3 · T+4:00–5:00 — polish, demo data, freeze

1. **Publish 2–3 real knowledge skills** with different audiences (e.g. `swift-mt103` → developer +
   compliance, `payments-policy` → product + compliance) so the role selector visibly changes the grid.
2. **Author one capability skill live-ready:** keep `change-impact-analysis` seeded, and update its
   `requires_tools` to include the new `analyze_impact` tool the moment B's endpoint lands — the skill
   should describe the tool that now exists.
3. Verify the stale badge still flips (re-ingest a source doc, watch the chip appear) — it is the one
   phase-1 behaviour your new write paths could plausibly have broken.
4. Run `scripts/smoke_m1.py` one last time; it must stay green with zero failures.
5. **Freeze at T+5:00.**

---

## P4 · T+5:00–6:00 — rehearsal

You narrate demo beats 3 and 4: the registry as a working catalogue, and the two Claude Desktop
profiles. Two full run-throughs with B driving the browser. Have the Desktop config open in a second
window — the moment someone asks "how do you stop product seeing dev tools", you show it rather than
describe it.

---

## Definition of done

- [ ] Integration commit pushed by T+0:30 and nobody blocked on a shared file afterwards
- [ ] Create / edit / delete capability skills; delete knowledge skills; 409 and 404 behave
- [ ] Generated `skill_md` cannot be hand-edited through the API (400 with a clear message)
- [ ] `audience` filters the REST list, the MCP tool list and the UI from one shared `visible_to`
- [ ] Every published skill appears as its own tool in Claude Desktop, with a real description
- [ ] Knowledge-skill tools answer a question with citations; capability-skill tools return the procedure
- [ ] Two Desktop profiles demonstrably expose different tool sets; write tools gated by `SKE_ALLOW_WRITE`
- [ ] `smoke_m1.py` green, including the new CRUD block

## Your risks

| Risk | Mitigation |
|---|---|
| Dynamic tool names collide or are rejected by the client | slugify to `[a-z0-9_]`, prefix `skill_`, cap 64 chars, dedupe by name before returning |
| Claude Desktop caches the tool list and your new skill doesn't show | tools are rebuilt per `list_tools()`; restart the client (document it in the README) rather than debugging it at T+5:30 |
| CRUD write path drifts from `publish()`'s metadata precedence | one `create_or_update` used by POST, PUT and the MCP write tools — publish() keeps its own path only for generated skills |
| Registry folder deleted while a manifest still references it | delete is registry-only by design; the source document is untouched and re-publishing is one click |
| UI edit of a generated skill silently diverges from its source | rejected server-side, and the stale badge remains the visible signal |
