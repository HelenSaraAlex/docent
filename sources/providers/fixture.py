"""Fixture provider — cut-line #1 (12_MEM_B.MD §7 / §P2). Owner: B.

Replays a recorded two-version page set instead of calling a live Confluence.
Incremental refresh is still REAL: the version numbers genuinely move and
`content_hash` genuinely changes on exactly one page, so `sync()`'s diff logic is
exercised for real — this only removes the network/auth dependency on stage.

One env var away: `SKE_SOURCE_PROVIDER=fixture` (read in `sync_service.get_provider`).

Generation model: the FIRST `list_pages()` call for a given provider instance
returns the "before" snapshot (v1 of everything); every call after that returns
the "after" snapshot (one page bumped to v2, with edited content). That mirrors
the real demo beat — "pre-sync the space, THEN edit the page, THEN hit Refresh
now" — without needing a live edit event to drive the transition.
"""
from __future__ import annotations

from sources.base import SourcePage

# 7 pages, one of which (beneficiary-data) gets edited between generation 0 and 1.
# Content deliberately echoes the compliance-checklist fixture (validate.json's
# "beneficiary address for payments > 10,000 EUR" rule) so a demo can run impact
# analysis with `base_document_id` = the compliance checklist and `target_document_id`
# = this Confluence-sourced product design doc, and get a real `impacted` row.
_PAGES = [
    {
        "page_id": "1179649",
        "title": "Beneficiary data",
        "version_v1": 4,
        "version_v2": 5,
        "body_v1": (
            "<h1>Beneficiary data</h1>"
            "<p>Beneficiary name and account number are captured on every payment "
            "instruction. Beneficiary address is captured where the customer supplies "
            "it but is <strong>not a mandatory field</strong> in the payment initiation "
            "form.</p>"
        ),
        "body_v2": (
            "<h1>Beneficiary data</h1>"
            "<p>Beneficiary name and account number are captured on every payment "
            "instruction. For payments above 10,000 EUR, the beneficiary's "
            "<strong>full postal address is now a mandatory field</strong> in the "
            "payment initiation form and the form will not submit without it.</p>"
        ),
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

    def __init__(self) -> None:
        self._calls = 0

    def _gen(self) -> int:
        """0 = before the edit, 1 = after. See module docstring."""
        return 0 if self._calls <= 1 else 1

    def list_pages(self, space: str) -> list[SourcePage]:
        self._calls += 1
        gen = self._gen()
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
        gen = self._gen()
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
