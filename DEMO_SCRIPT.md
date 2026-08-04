# Demo Script

> **PLACEHOLDER — owner: M4.** Written on Day 2 (P4) and rehearsed twice at CP5.
> M4 owns the clicker and runs the demo.

Five beats (integration contract §12):

1. **Tab 1 · Semantic Query** — M2 narrates. Upload the small live-upload PDF, watch the
   five ingest stages move, ask a question, land on a grounded answer with
   content-type-badged citations and the token-usage chip.
   *"That's better-than-RAG retrieval — typed and cited."*
2. **Tab 2 · Generate Skill** — M1 narrates. Generate on the same doc, show the SKILL.md
   preview, publish it.
   *"RAG answers one question. A skill teaches the model the whole domain — and we compiled it automatically."*
3. **Tab 3 · Registry** — search, load the skill.
4. **Tab 4 · Validation** — M3 narrates. Rules doc = the compliance checklist,
   checked doc = the payments policy. Pass/fail rows with dual citations.
5. **MCP · Claude Desktop** — M3 narrates. `compress_document` → `generate_skill` →
   `load_skill` → `validate_document`.
   *"Same services, zero duplicated logic, now driven by an agent."*

## Pre-flight checklist (D2 16:30–16:50)

- [ ] `/api/health` lists all five routers
- [ ] Demo corpus pre-ingested, every status `done`
- [ ] One small PDF (5–15 pages) held back for the live upload beat, <30s ingest
- [ ] `data/` backed up (`tar -czf /tmp/data_backup.tgz data/`)
- [ ] Claude Desktop MCP server connected, all six tools listed
- [ ] Reconcile `+/~/-` diff reproducible on a re-ingest
- [ ] Browser zoom set, terminal font size up, notifications off
- [ ] 16:50 hands off keyboards
