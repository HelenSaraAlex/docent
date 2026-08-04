"""Stage 2: block stream -> section tree — owner: M1. STUB.

Fold the flat block stream into a tree using heading levels and clause numbering
(e.g. 2.3.1). Numbered clauses become their own sections even without a heading
font change — that regex fallback is the mitigation for design doc §15 risk 1.
"""
from __future__ import annotations

from backend.models.core import Block, Section


def build_tree(blocks: list[Block], document_id: str) -> list[Section]:
    raise NotImplementedError("M1: parser/structurer.build_tree")
