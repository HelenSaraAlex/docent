---
name: change-impact-analysis
description: Load when a document has been added to or updated in a knowledge base and you need the affected modules and required changes — including anything the new wording now contradicts. Run this before a human reviews the change request list.
type: capability
requires_tools: [analyze_impact, list_knowledge_bases, compress_document, query_document, validate_document, generate_skill]
operates_on: [one changed document against one registered knowledge base]
version: 2
---

# Change-Impact Analysis

Given a **new or updated document** and an **existing knowledge base**, surface the areas
of that knowledge base which now have to change — separating the ones the change
**contradicts** outright from the ones it merely **impacts**. This is the §17 update-diff
and the §18 cross-document validation applied across a whole knowledge base: the semantic
join is cheap because both sides are already parsed into typed, embedded units.

A **knowledge base** here is a published *knowledge skill* in the registry. Its domain
slug (`payments-design`) is the handle; it resolves to every ingested document in that
domain, so evidence is retrieved across all of them in one scoped query rather than from
a single hand-picked file. `list_knowledge_bases` enumerates them.

**This workflow is assisted, not authoritative.** It surfaces the candidate impacts a
human would otherwise hunt manually. A reviewer confirms every row before it becomes a
change request.

## When to use this skill

Use it when:

- a document was **added** to a knowledge base and may conflict with what is already
  there;
- a document already **in** a knowledge base was re-issued, amended or synced with new
  wording;
- a policy, regulation or standard changed outside the KB and a product/design knowledge
  base exists in the registry;
- someone asks "what do we have to change because of this?" rather than "what does this
  say?" (the latter is plain `query_document`).

Do **not** use it to prove compliance. Use `validate_document` for a rule-by-rule
pass/fail report against a single document.

## Inputs

| Input | Meaning |
|---|---|
| `base_document_id` | The document that was added or updated. Must be ingested (`compress_document`). |
| `target_kb` | The knowledge base to check — the domain slug of a published knowledge skill. Evidence comes from every ingested document in it. |
| `target_document_id` (legacy) | A single document to judge instead of a KB. Treated as a one-document knowledge base. |
| `changed_unit_ids` (optional) | The unit ids a source refresh reported as changed (`sync_source` returns them per page). Supplying them turns the fan-out into a true delta. |
| `max_units` (optional) | Cap on assessed change units, 1–20 (default 20). |

The base document is **always excluded from the knowledge base**, so a document that is
itself a member is never judged against its own wording. The exclusion is reported in
`notes`, never silent.

## Statuses

| Status | Meaning |
|---|---|
| `contradicts` | The KB already states something the change conflicts with — both cannot be true. Always `high` severity, always sorts first. |
| `impacted` | No direct conflict, but the KB must change, or is silent where the change now requires something explicit. |
| `unclear` | The retrieved excerpts do not address it. **Absence of evidence is not absence of impact** — never report this as settled. |
| `no_change` | An excerpt already satisfies the change. |

`contradicts` and `no_change` both require retrieved evidence. A verdict of either with
an empty excerpt list is downgraded to `unclear` by the service, not merely discouraged
in the prompt.

## Procedure

**Step 0 — use the tool if it is available.** This workflow is implemented as a single
call: `analyze_impact {base_document_id: <the document that changed>, target_kb: <the
knowledge base domain>, max_units?: 20, changed_unit_ids?: [...]}`. It runs steps 2–5
below — Δ selection, KB-scoped fan-out, grounded judging and module roll-up — with the
same guardrails, and returns the report already shaped: `summary`, `notes`, `modules[]`
(the table to show a human) and `rows[]` (the audit trail, each carrying `module`,
`status`, `severity`, `required_change`, `explanation` and dual `evidence_citations`).

Direction matters and is the easiest thing to get backwards: **base is the document that
changed; the KB is what gets judged.** Call `list_knowledge_bases` first rather than
guessing a domain slug. When a Confluence refresh has just reported which units moved,
pass them as `changed_unit_ids` so only the delta is assessed.

Run steps 1–6 by hand only when `analyze_impact` is unavailable (an older server profile,
or a source the service cannot reach). The manual path and the tool are deliberately the
same procedure, so their reports are comparable.

1. **Ingest / refresh both sides.** Call `compress_document {document_id}` on the changed
   document and on each KB member. Check that the changed document actually contains
   `ValidationRule` / `Specification` / `Definition` / `Exception` units. If it contains
   none, say so and assess its narrative units instead — a declared wide scan beats a
   silent empty report.
2. **Diff (Δ set).** If a prior version exists, take the units whose `content_hash`
   changed plus units that are new; unit ids are structural, so the same clause keeps its
   id across versions (§17.1). With no prior version — the case for a newly added
   document — treat every typed unit as changed and say so in the report header.
3. **Fan out, scoped to the KB.** For each Δ unit, call `query_document {question: <the
   unit text>, document_id: <each KB member>, top_k: 5}` and merge the hits. Never query
   unscoped: an unscoped query retrieves the changed document's own words back and every
   row looks settled.
4. **Judge.** For each (Δ unit, retrieved KB excerpts) pair, decide from the retrieved
   text only: does the KB contradict this, does it have to change, or is it already
   satisfied? Name the affected **module** from the excerpt headings — the area a person
   on the team would name ("Sanctions Screening"), not a section number.
5. **Roll up.** Group rows by module. A module's status and severity are the **worst** of
   its rows, so one contradiction makes the whole module a contradiction. Drop
   `no_change` rows from the table — they have nothing to put in a "required change"
   column — but keep them in the row-level detail.
6. **Hand off.** State explicitly that each row needs human confirmation, and list the Δ
   units for which nothing relevant was retrieved — those are gaps, not passes.

## MCP call order

```
list_knowledge_bases()
   -> analyze_impact(base_document_id=<changed doc>, target_kb=<kb domain>)   <- the one-call path
```

Manual equivalent, when the tool is not on the server profile:

```
compress_document(changed doc)  ->  compress_document(each KB member)
      -> [per Δ unit] query_document(unit text, document_id=<each KB member>)
      -> validate_document(rules_document_id=changed doc, checked_document_id=<KB member>)
      -> group by module -> report
   (optional) generate_skill(KB member) to refresh the knowledge skill afterwards
```

## Report format

Lead with the module table — this is the answer:

| Affected module | Status | Severity | Where in the KB | Required change |
|---|---|---|---|---|
| Payment Approval Limits | contradicts | high | Payments Platform Design Spec § 7.1 | Lower the dual-approval threshold from 50,000 EUR to 25,000 EUR in the approval matrix |
| Beneficiary Data Capture | impacted | high | Design Spec § 3.2 · Onboarding Runbook § 2.1 | Make beneficiary postal address mandatory above 10,000 EUR |
| Returns And Callbacks | unclear | medium | Payments Policy V3 § 6.2 | Review manually — the callback payload is not described in the KB |

Then the per-change detail underneath, one entry per Δ unit.

Rules:

- every detail row cites **both** sides by `document_title` + `section_path`;
- `severity` ∈ `high | medium | low` — always `high` for a contradiction; `high` when a
  mandatory rule has no supporting KB content; `medium` when partial or ambiguous; `low`
  for wording changes;
- a Δ unit with no relevant KB excerpt is reported as **`unclear` — nothing retrieved**,
  never as settled (§18.2 edge case);
- name the KB and list the documents evidence was drawn from, so the reader knows the
  search space;
- close with a token-usage line and the count of modules awaiting review.

## Guardrails

- Answer only from retrieved text. If the knowledge base does not support a conclusion,
  say "not found in the knowledge base" rather than inferring intent.
- Never claim a contradiction without quoting the KB wording it contradicts.
- Do not edit either side. This workflow reads and reports.
- Semantic matching produces false positives and false negatives; a reviewer confirms each
  row **and** each new change↔module link before it is treated as traceability (§19.5).
- Re-run after either side is re-ingested: a changed source makes an old report stale in
  exactly the way it makes a published knowledge skill stale (§17.2).
