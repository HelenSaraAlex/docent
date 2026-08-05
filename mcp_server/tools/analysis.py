"""analyze_impact MCP tool (12_MEM_B.MD §5.5) — owner: B.

No logic here — delegates straight to `backend.services.impact_service`. Real prose
in the schema per mcp_server/server.py's rule: the schema IS the agent's
documentation.
"""
from __future__ import annotations

from backend.services import impact_service, kb_service


def _str(desc: str) -> dict:
    return {"type": "string", "description": desc}


TOOLS: dict[str, dict] = {
    "analyze_impact": {
        "description": (
            "Given a document that was just added or updated, find every place an existing "
            "knowledge base has to change to keep up — including the places it now directly "
            "contradicts. Reads change-worthy units (rules, exceptions, specifications, "
            "definitions) out of the base document and judges the knowledge base against "
            "each one, retrieving the KB's own wording, across all of its member documents, "
            "as evidence. A knowledge base is a published knowledge skill: pass its domain "
            "slug as target_kb (use list_knowledge_bases to see them). Every row comes back "
            "as contradicts, impacted, no_change or unclear, with a severity, the affected "
            "module, the concrete required change, an explanation and dual citations. The "
            "rows are also rolled up into `modules`: one entry per affected area of the KB "
            "with its required changes — that roll-up is the table to show a human. Absence "
            "of evidence is reported as unclear, never as impacted or contradicts."),
        "schema": {
            "type": "object",
            "properties": {
                "base_document_id": _str(
                    "The NEW OR UPDATED document: the document whose rules/specifications/"
                    "definitions are read as the changes to propagate."),
                "target_kb": _str(
                    "The KNOWLEDGE BASE to judge: the domain slug of a published knowledge "
                    "skill. Evidence is retrieved from every ingested document in it. The "
                    "base document is automatically excluded, so a document that is itself "
                    "a member of this KB is never judged against itself."),
                "target_document_id": _str(
                    "Legacy single-document target, used only when target_kb is omitted. "
                    "Treated as a one-document knowledge base."),
                "max_units": {"type": "integer", "minimum": 1, "maximum": 20, "default": 20,
                              "description": "Cap on how many changed units to assess (default 20)."},
            },
            "required": ["base_document_id"],
        },
        "handler": lambda a: impact_service.analyze_impact(
            a["base_document_id"], a.get("target_document_id"),
            int(a.get("max_units") or 20), target_kb=a.get("target_kb")),
    },
    "list_knowledge_bases": {
        "description": (
            "List the knowledge bases available to analyze_impact. A knowledge base is a "
            "published knowledge skill in the registry; each entry carries its domain slug "
            "(the value to pass as target_kb), its name and description, and the ingested "
            "documents it resolves to. Call this before analyze_impact rather than guessing "
            "a domain slug."),
        "schema": {"type": "object", "properties": {}, "required": []},
        "handler": lambda a: kb_service.list_kbs(),
    },
}
