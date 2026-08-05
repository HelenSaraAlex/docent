---
name: change-impact-analysis
description: Load when a policy or regulation has changed and you need to find the product design changes it forces — run this before a human reviews the change request list.
type: capability
requires_tools: [analyze_impact, compress_document, query_document, validate_document, generate_skill]
operates_on: [any two registered knowledge bases]
version: 1
---

# Change-Impact Analysis

Given a **changed policy document** and a **product knowledge base**, surface the design
changes the policy now requires. This is the §17 update-diff and the §18 cross-document
validation applied across two knowledge bases: the semantic join is cheap because both
sides are already parsed into typed, embedded units.

**This workflow is assisted, not authoritative.** It surfaces the candidate impacts a
human would otherwise hunt manually. A reviewer confirms every row before it becomes a
change request.

## When to use this skill

Use it when:

- a policy, regulation or standard has been re-issued, amended, or newly introduced, and a
  product/design knowledge base exists in the registry;
- someone asks "what do we have to change because of this?" rather than "what does this
  say?" (the latter is plain `query_document`);
- a compliance review needs a starting list of affected design areas with citations on
  both sides.

Do **not** use it to prove compliance. Use `validate_document` for a rule-by-rule
pass/fail report against a single document.

## Inputs

| Input | Meaning |
|---|---|
| `changed_document_id` | The policy that changed. Must be ingested (`compress_document`). |
| `product_document_id` | The design/product KB to search for impact. Must be ingested. |
| `prior_manifest` (optional) | The previous version of the policy, if you have it — enables a true diff instead of treating every rule as new. |
| `changed_unit_ids` (optional) | The unit ids a source refresh reported as changed (`sync_source` returns them per page). Supplying them turns the fan-out into a true delta. |

## Procedure

**Step 0 — use the tool if it is available.** This workflow is now implemented as a single
call: `analyze_impact {base_document_id: <the policy that changed>, target_document_id:
<the design / product KB>, max_units?: 20}`. It runs steps 2–5 below — Δ selection,
scoped fan-out, grounded judging and aggregation — with the same guardrails, and returns
the report already shaped (`summary`, `notes`, and `rows[]` carrying `status`, `severity`,
`required_change`, `explanation` and dual `evidence_citations`). Direction matters and is
the easiest thing to get backwards: **base is the document that changed; target is the
document judged for impact.** When a Confluence refresh has just reported which units
moved, pass them as `changed_unit_ids` so only the delta is assessed.

Run steps 1–6 by hand only when `analyze_impact` is unavailable (an older server profile,
or a source the service cannot reach). The manual path and the tool are deliberately the
same procedure, so their reports are comparable.

1. **Ingest / refresh both sides.** Call `compress_document {document_id}` on the changed
   policy and on the product KB. The tool returns section counts and content-type counts —
   check that the policy actually contains `ValidationRule` units. If it contains none, say
   so and stop: the analysis has no rules to fan out from.
2. **Diff (Δ set).** If a prior version exists, take the units whose `content_hash`
   changed plus units that are new; unit ids are structural, so the same clause keeps its
   id across versions (§17.1). With no prior version, treat every `ValidationRule`,
   `Exception` and `Specification` unit as changed and say so in the report header.
3. **Fan out.** For each Δ unit, call
   `query_document {question: <the rule text>, document_id: <product_document_id>, top_k: 5}`.
   Scope the query to the product KB — an unscoped query silently retrieves the policy's
   own words back and every row looks compliant.
4. **Judge.** For each (Δ unit, retrieved product section) pair, decide from the retrieved
   text only: does the design still comply, and what change is required? Prefer
   `validate_document {rules_document_id: <policy>, checked_document_id: <product KB>}`
   when you want the whole rule set judged in one call — it applies the same grounding
   guardrail and returns dual citations already shaped.
5. **Aggregate.** Emit the report below, ordered by severity then by policy section path.
6. **Hand off.** State explicitly that each row needs human confirmation, and list the Δ
   units for which nothing relevant was retrieved — those are gaps, not passes.

## MCP call order

```
analyze_impact(base_document_id=policy, target_document_id=product KB)   <- the one-call path
```

Manual equivalent, when the tool is not on the server profile:

```
compress_document(policy)  ->  compress_document(product KB)
      -> [per Δ unit] query_document(rule text, document_id=product KB)
      -> validate_document(rules_document_id=policy, checked_document_id=product KB)
      -> report
   (optional) generate_skill(product KB) to refresh the product knowledge skill afterwards
```

## Report format

| Policy change (§ path) | Affected product area (§ path) | Current design | Required change | Severity |
|---|---|---|---|---|
| § 2.4 beneficiary address now mandatory above 10k EUR | § 4.1 Beneficiary data | Captures name + account only | Add address capture + validation to the beneficiary form | high |

Rules:

- every row cites **both** sides by `section_path`;
- `severity` ∈ `high | medium | low` — `high` when a mandatory rule has no supporting
  design, `medium` when the design is partial or ambiguous, `low` for wording changes;
- a Δ unit with no relevant product section is reported as **`unclear` — no design found**,
  never as compliant (§18.2 edge case);
- close with a token-usage line and the count of rows awaiting review.

## Guardrails

- Answer only from retrieved text. If the product KB does not support a conclusion, say
  "not found in the provided document" rather than inferring intent.
- Do not edit either knowledge base. This workflow reads and reports.
- Semantic matching produces false positives and false negatives; a reviewer confirms each
  row **and** each new policy↔product link before it is treated as traceability (§19.5).
- Re-run after either side is re-ingested: a changed source makes an old report stale in
  exactly the way it makes a published knowledge skill stale (§17.2).
