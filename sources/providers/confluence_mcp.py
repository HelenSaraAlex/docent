"""Live Confluence provider (12_MEM_B.MD §P2). Owner: B.

Talks to Confluence Cloud's REST API v2 directly over HTTPS (basic auth: account
email + API token) rather than shelling out to a separate MCP server process —
one fewer moving part on stage, same external system either way. If your org
standardizes on a dedicated Confluence MCP connector instead, swap this module's
two methods for MCP tool calls; `SourceProvider` is the seam that makes that a
drop-in change with zero blast radius on `sync_service`.

Configured via env (never hardcoded, matching backend/config.py's convention):
    CONFLUENCE_BASE_URL   e.g. https://your-domain.atlassian.net/wiki
    CONFLUENCE_EMAIL      the Atlassian account email
    CONFLUENCE_API_TOKEN  https://id.atlassian.com/manage-profile/security/api-tokens

Any of these missing, or the connector being unreachable/unauthenticated, raises —
`sync_service.sync()` catches it and reports `status:"error"` with the message
verbatim (12_MEM_B.MD P3.3: "an unreachable connector must leave status:'error'
with a readable message, not a spinner"). It never falls back to fixture data
silently — that would be indistinguishable from a real, working sync.
"""
from __future__ import annotations

import logging
import os

from sources.base import SourcePage
from sources.env import env
from sources.html_to_md import html_to_md

log = logging.getLogger(__name__)

_TIMEOUT_S = 15


class ConfluenceConfigError(RuntimeError):
    """Raised when the connector's env vars are missing — never retried."""


def _config() -> tuple[str, str, str]:
    # env() reads os.environ first, then `.env` — see sources/env.py for why.
    base = env("CONFLUENCE_BASE_URL").rstrip("/")
    email = env("CONFLUENCE_EMAIL")
    token = env("CONFLUENCE_API_TOKEN")
    if not (base and email and token):
        raise ConfluenceConfigError(
            "Confluence connector not configured — set CONFLUENCE_BASE_URL, "
            "CONFLUENCE_EMAIL and CONFLUENCE_API_TOKEN, or set "
            "SKE_SOURCE_PROVIDER=fixture to demo against recorded pages."
        )
    return base, email, token


class ConfluenceMCPProvider:
    kind = "confluence"

    def __init__(self) -> None:
        self._space_ids: dict[str, str] = {}

    def _session(self):
        import requests

        base, email, token = _config()
        s = requests.Session()
        s.auth = (email, token)
        s.headers.update({"Accept": "application/json"})
        return s, base

    def _space_id(self, s, base: str, space: str) -> str:
        """Resolve a space KEY (what a human types: `PAY`) to the numeric space id
        that `/api/v2/pages` requires. Passing the key straight through as
        `space-id` — which reads plausibly — 400s on every request, so the live path
        would never work. A numeric input is passed through untouched, and the
        lookup is memoised per process because the mapping never changes.
        """
        space = (space or "").strip()
        if space.isdigit():
            return space
        if space in self._space_ids:
            return self._space_ids[space]
        resp = s.get(f"{base}/api/v2/spaces", params={"keys": space, "limit": 1},
                     timeout=_TIMEOUT_S)
        resp.raise_for_status()
        results = resp.json().get("results") or []
        if not results:
            raise FileNotFoundError(
                f"Confluence space key {space!r} not found (or the API token has no "
                f"access to it)")
        space_id = str(results[0]["id"])
        self._space_ids[space] = space_id
        log.info("[confluence] resolved space key=%s -> space-id=%s", space, space_id)
        return space_id

    def list_pages(self, space: str) -> list[SourcePage]:
        """Cheap: id/title/version only — no body is requested, which is what keeps
        this light enough to run on every scheduler tick."""
        s, base = self._session()
        out: list[SourcePage] = []
        cursor = f"{base}/api/v2/pages"
        params = {"space-id": self._space_id(s, base, space), "limit": 100,
                  "status": "current"}
        while cursor:
            resp = s.get(cursor, params=params, timeout=_TIMEOUT_S)
            resp.raise_for_status()
            data = resp.json()
            for p in data.get("results", []):
                out.append(SourcePage(
                    page_id=str(p["id"]),
                    title=p.get("title", ""),
                    version=int((p.get("version") or {}).get("number", 0)),
                    updated_at=(p.get("version") or {}).get("createdAt", ""),
                    url=f"{base}{p.get('_links', {}).get('webui', '')}",
                    body_html="", body_md="",
                ))
            nxt = (data.get("_links") or {}).get("next")
            cursor = f"{base}{nxt}" if nxt else None
            params = {}       # `next` already carries the query string
        log.info("[confluence] list_pages space=%s pages=%d", space, len(out))
        return out

    def fetch_page(self, page_id: str) -> SourcePage:
        """Expensive: pulls the storage-format body and converts it to markdown."""
        s, base = self._session()
        resp = s.get(f"{base}/api/v2/pages/{page_id}",
                     params={"body-format": "storage"}, timeout=_TIMEOUT_S)
        resp.raise_for_status()
        p = resp.json()
        html = ((p.get("body") or {}).get("storage") or {}).get("value", "")
        return SourcePage(
            page_id=str(p["id"]),
            title=p.get("title", ""),
            version=int((p.get("version") or {}).get("number", 0)),
            updated_at=(p.get("version") or {}).get("createdAt", ""),
            url=f"{base}{p.get('_links', {}).get('webui', '')}",
            body_html=html,
            body_md=html_to_md(html),
        )
