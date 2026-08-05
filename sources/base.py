"""Source provider protocol (12_MEM_B.MD §P2). Owner: B.

`list_pages` is the CHEAP call — metadata + version only, no body. `fetch_page` is
the EXPENSIVE call — body included. That split is the entire incrementality story:
`sync_service.sync()` calls `list_pages` first and only calls `fetch_page` for pages
whose remote `version` has moved past what is on disk.
"""
from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel


class SourcePage(BaseModel):
    page_id: str
    title: str
    version: int
    updated_at: str = ""
    url: str = ""
    body_html: str = ""
    body_md: str = ""


class SourceProvider(Protocol):
    kind: str

    def list_pages(self, space: str) -> list[SourcePage]:
        """Cheap: every page in the space with its current version, NO body."""
        ...

    def fetch_page(self, page_id: str) -> SourcePage:
        """Expensive: one page, with its body populated."""
        ...
