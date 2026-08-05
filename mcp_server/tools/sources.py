"""list_sources / sync_source MCP tools (12_MEM_B.MD §5.5) — owner: B.

No logic here — delegates straight to `backend.services.sync_service`.
"""
from __future__ import annotations

from backend.services import sync_service


def _str(desc: str) -> dict:
    return {"type": "string", "description": desc}


TOOLS: dict[str, dict] = {
    "list_sources": {
        "description": (
            "List every configured Confluence source: space, label, domain, enabled state, "
            "refresh interval, sync status (idle/syncing/error), page count and the result of "
            "its last sync (pages seen/changed/skipped, units upserted/deleted). Use this to see "
            "what knowledge bases are backed by a live Confluence space before deciding whether "
            "to trigger a refresh."),
        "schema": {"type": "object", "properties": {}},
        "handler": lambda a: sync_service.list_sources(),
    },
    "sync_source": {
        "description": (
            "Trigger an incremental refresh of one Confluence source right now. Only pages "
            "whose version has changed since the last sync are re-fetched and re-ingested; "
            "unchanged pages are skipped entirely, so this is cheap to call repeatedly. Returns "
            "the sync result: pages seen/changed/skipped/deleted, units upserted/deleted, and "
            "which pages changed with their old/new version and changed unit ids — feed those "
            "unit ids into analyze_impact's base document to see what downstream design needs "
            "to change."),
        "schema": {
            "type": "object",
            "properties": {"source_id": _str(
                "The source id to sync, from list_sources.")},
            "required": ["source_id"],
        },
        "handler": lambda a: sync_service.sync(a["source_id"]),
    },
}
