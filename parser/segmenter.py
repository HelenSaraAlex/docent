"""Stage 3: section -> semantic units — owner: M1. STUB.

Split leaf sections on natural boundaries (a table is one unit, a warning callout
is one unit). Guardrail: soft max ~800 tokens, never mid-sentence, never mid-table.
"""
from __future__ import annotations

from backend.models.core import ContentType, Section, SemanticUnit


def segment_section(section: Section, document_id: str) -> list[SemanticUnit]:
    raise NotImplementedError("M1: parser/segmenter.segment_section")


def heuristic_type(text: str, block_kind: str = "paragraph") -> ContentType:
    """FROZEN import path: `from parser.segmenter import heuristic_type` (contract §6).

    Regex-only classifier. M2's enricher uses this when ENRICH_ENABLED=false
    (cut-line #4): "must/shall" -> ValidationRule, "Note:/Warning:" -> Warning,
    "e.g./Example" -> Example, else Overview.
    """
    raise NotImplementedError("M1: parser/segmenter.heuristic_type")
