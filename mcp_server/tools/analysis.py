"""analyze_impact MCP tool (12_MEM_B.MD §5.5) — owner: B.

No logic here — delegates straight to `backend.services.impact_service`. Real prose
in the schema per mcp_server/server.py's rule: the schema IS the agent's
documentation.
"""
from __future__ import annotations

from backend.services import impact_service


def _str(desc: str) -> dict:
    return {"type": "string", "description": desc}


TOOLS: dict[str, dict] = {
    "analyze_impact": {
        "description": (
            "Given a policy document that just changed, find every place a design or product "
            "knowledge-base document needs to change to keep up. Reads change-worthy units "
            "(rules, exceptions, specifications, definitions) out of the base document and "
            "judges the target document against each one, retrieving the target's own wording "
            "as evidence. Every row comes back as impacted, no_change or unclear, with a "
            "severity, the concrete required change (when impacted), an explanation, and dual "
            "citations. Absence of evidence is reported as unclear, never as impacted."),
        "schema": {
            "type": "object",
            "properties": {
                "base_document_id": _str(
                    "The CHANGED POLICY: the document whose rules/specifications/definitions "
                    "are read as the changes to propagate."),
                "target_document_id": _str(
                    "The DESIGN / PRODUCT KB: the document that is judged, and from which "
                    "evidence is retrieved. This is the document that may now be out of date."),
                "max_units": {"type": "integer", "minimum": 1, "maximum": 20, "default": 20,
                              "description": "Cap on how many changed units to assess (default 20)."},
            },
            "required": ["base_document_id", "target_document_id"],
        },
        "handler": lambda a: impact_service.analyze_impact(
            a["base_document_id"], a["target_document_id"], int(a.get("max_units") or 20)),
    },
}
