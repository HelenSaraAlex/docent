"""Fixture provider — cut-line #1 (12_MEM_B.MD §7 / §P2). Owner: B.

Replays a recorded two-version page set instead of calling a live Confluence.
Incremental refresh is still REAL: the version numbers genuinely move and
`content_hash` genuinely changes on exactly one page, so `sync()`'s diff logic is
exercised for real — this only removes the network/auth dependency on stage.

One env var away: `SKE_SOURCE_PROVIDER=fixture` (read by `sync_service._env`, which
checks `os.environ` *and* `.env`).

Generation model: the caller (`sync_service._arm_generation`) tells us which
snapshot to serve, derived from persisted source state — never from an in-process
call counter, which a rehearsal consumes and a backend restart rewinds. Generation
0 is "before the edit" (the space as first published); generation 1 is "after the
edit" (page 1179649 bumped v4 -> v5, three paragraphs rewritten and one section
retired). Default is 0 so a provider used without arming is the "before" state.
`SKE_FIXTURE_GEN=0|1` forces it.

The edited page is deliberately built so the unit-level diff is the demo sentence
"1 changed, 3 units upserted, 1 deleted": four `<h2>` sections in v1, three of them
rewritten in v2, and the LAST one dropped. Dropping the last section (rather than a
middle one) matters — `unit_id` is structural (`document_id|section_path|ordinal`),
so removing a middle section would shift every later section's path and report a
pile of spurious deletes.
"""
from __future__ import annotations

from sources.base import SourcePage
from sources.env import env

# 7 pages, one of which (beneficiary-data) gets edited between generation 0 and 1.
# Content deliberately echoes the compliance-checklist fixture (validate.json's
# "beneficiary address for payments > 10,000 EUR" rule) so a demo can run impact
# analysis with `base_document_id` = the compliance checklist and `target_document_id`
# = this Confluence-sourced product design doc, and get a real `impacted` row.
_BENEFICIARY_V1 = (
    "<h1>Beneficiary data</h1>"
    "<p>This page describes what the payment initiation form captures about the "
    "beneficiary, and how those fields are validated before a payment is released.</p>"

    "<h2>1 Capture rules</h2>"
    "<p>Beneficiary name and account number are captured on every payment "
    "instruction. Beneficiary address is captured where the customer supplies it "
    "but is <strong>not a mandatory field</strong> in the payment initiation form.</p>"

    "<h2>2 Threshold validation</h2>"
    "<p>The form applies a single validation threshold: payments above 50,000 EUR "
    "are routed to manual review. No address-specific validation is applied at any "
    "threshold.</p>"

    "<h2>3 Screening handoff</h2>"
    "<p>The capture service passes name and account number to sanctions screening. "
    "Address is not included in the screening payload.</p>"

    "<h2>4 Legacy fax instructions</h2>"
    "<p>Payments received by fax are keyed in by the operations team using the same "
    "form. This channel is retired at the end of the current quarter.</p>"
)

_BENEFICIARY_V2 = (
    "<h1>Beneficiary data</h1>"
    "<p>This page describes what the payment initiation form captures about the "
    "beneficiary, and how those fields are validated before a payment is released.</p>"

    "<h2>1 Capture rules</h2>"
    "<p>Beneficiary name and account number are captured on every payment "
    "instruction. For payments above 10,000 EUR, the beneficiary's <strong>full "
    "postal address is now a mandatory field</strong> in the payment initiation "
    "form and the form will not submit without it.</p>"

    "<h2>2 Threshold validation</h2>"
    "<p>The form applies two validation thresholds: payments above 10,000 EUR are "
    "blocked until a complete beneficiary address is present, and payments above "
    "50,000 EUR are additionally routed to manual review.</p>"

    "<h2>3 Screening handoff</h2>"
    "<p>The capture service passes name, account number and the full beneficiary "
    "address to sanctions screening, so that address-based matches are evaluated "
    "before release.</p>"
)

_PAGES = [
    {
        "page_id": "1179649",
        "title": "Beneficiary data",
        "version_v1": 4,
        "version_v2": 5,
        "body_v1": _BENEFICIARY_V1,
        "body_v2": _BENEFICIARY_V2,
    },
    {
        "page_id": "1179650",
        "title": "Sanctions screening",
        "version_v1": 2, "version_v2": 2,
        "body_v1": "<h1>Sanctions screening</h1><p>Every payment is screened against "
                   "the applicable sanctions lists before release.</p>",
        "body_v2": None,
    },
    {
        "page_id": "1179651",
        "title": "Returns and cancellations",
        "version_v1": 3, "version_v2": 3,
        "body_v1": "<h1>Returns and cancellations</h1><p>A payment rejected by the "
                   "beneficiary bank is returned to the originating account without "
                   "deduction of fees.</p>",
        "body_v2": None,
    },
    {
        "page_id": "1179652",
        "title": "Audit trail",
        "version_v1": 1, "version_v2": 1,
        "body_v1": "<h1>Audit trail</h1><p>Every state change on a payment is written "
                   "to an append-only audit log.</p>",
        "body_v2": None,
    },
    {
        "page_id": "1179653",
        "title": "API rate limits",
        "version_v1": 2, "version_v2": 2,
        "body_v1": "<h1>API rate limits</h1><p>The payments API enforces 50 requests "
                   "per second per client id.</p>",
        "body_v2": None,
    },
    {
        "page_id": "1179654",
        "title": "Currency support",
        "version_v1": 1, "version_v2": 1,
        "body_v1": "<h1>Currency support</h1><p>EUR, USD and GBP are supported at "
                   "launch; additional currencies are on the roadmap.</p>",
        "body_v2": None,
    },
    {
        "page_id": "1179655",
        "title": "Rollout plan",
        "version_v1": 1, "version_v2": 1,
        "body_v1": "<h1>Rollout plan</h1><p>Phase 1 ships to the EU region; phase 2 "
                   "adds APAC.</p>",
        "body_v2": None,
    },
]


class FixtureProvider:
    kind = "confluence"

    def __init__(self, generation: int | None = None) -> None:
        forced = env("SKE_FIXTURE_GEN")
        if generation is None and forced in ("0", "1"):
            generation = int(forced)
        self._gen = 1 if generation == 1 else 0

    def set_generation(self, generation: int) -> None:
        """Called by `sync_service._arm_generation` before every `list_pages`, so the
        snapshot served is a function of persisted state, not of how many times this
        process has been asked."""
        self._gen = 1 if int(generation) == 1 else 0

    @property
    def generation(self) -> int:
        return self._gen

    def list_pages(self, space: str) -> list[SourcePage]:
        gen = self._gen
        return [
            SourcePage(
                page_id=p["page_id"],
                title=p["title"],
                version=p["version_v2"] if gen else p["version_v1"],
                updated_at="",
                url=f"https://fixture.atlassian.net/wiki/spaces/{space}/pages/{p['page_id']}",
                body_html="", body_md="",       # cheap call: no body
            )
            for p in _PAGES
        ]

    def fetch_page(self, page_id: str) -> SourcePage:
        gen = self._gen
        rec = next((p for p in _PAGES if p["page_id"] == page_id), None)
        if rec is None:
            raise FileNotFoundError(f"fixture has no page_id={page_id}")
        body = (rec["body_v2"] if gen else None) or rec["body_v1"]
        version = rec["version_v2"] if gen else rec["version_v1"]
        return SourcePage(
            page_id=rec["page_id"], title=rec["title"], version=version,
            updated_at="", url=f"https://fixture.atlassian.net/wiki/pages/{page_id}",
            body_html=body, body_md="",
        )
