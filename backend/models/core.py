"""FROZEN — Canonical Document Model (integration contract §4).

Owner: M1. Everyone imports from here. NOBODY redefines these types.
Changes require a channel post with the exact diff + M1 applying it.
"""
from __future__ import annotations
from enum import Enum
from typing import Literal, Optional
from pydantic import BaseModel, Field


class ContentType(str, Enum):
    DEFINITION       = "Definition"
    PROCEDURE        = "Procedure"
    VALIDATION_RULE  = "ValidationRule"
    WARNING          = "Warning"
    EXAMPLE          = "Example"
    SPECIFICATION    = "Specification"
    FAQ              = "FAQ"
    EXCEPTION        = "Exception"
    OVERVIEW         = "Overview"          # fallback


BlockKind = Literal["heading", "paragraph", "list_item", "table", "code", "callout"]


class Block(BaseModel):
    text: str
    kind: BlockKind = "paragraph"
    level_hint: Optional[int] = None        # 1..6 for headings, else None
    style_hints: dict = Field(default_factory=dict)   # {size, bold, font, bbox}
    page: Optional[int] = None
    order_index: int = 0


class SemanticUnit(BaseModel):
    id: str                                 # structural id, see §5
    document_id: str
    section_id: str
    section_path: str                       # "2 > 2.3 > 2.3.1"
    heading: str = ""
    content: str                            # VERBATIM source text — this is what gets cited
    block_kind: BlockKind = "paragraph"     # dominant kind of the blocks that formed this unit
    content_type: ContentType = ContentType.OVERVIEW
    summary: str = ""
    keywords: list[str] = Field(default_factory=list)
    order_index: int = 0
    token_count: int = 0
    content_hash: str = ""
    page: Optional[int] = None


class Section(BaseModel):
    id: str
    heading: str
    level: int                              # 1..6
    path: str
    order_index: int = 0
    children: list["Section"] = Field(default_factory=list)
    units: list[SemanticUnit] = Field(default_factory=list)


class Relationship(BaseModel):
    type: Literal["validates", "supersedes", "references", "implements"]
    target_document_id: str


class DocumentManifest(BaseModel):
    id: str
    title: str
    source_format: str                      # "pdf" | "md"
    domain: str = "general"
    created_at: str                         # ISO8601
    checksum: str                           # sha256 of raw file
    manifest_version: int = 1
    filename: str = ""
    relationships: list[Relationship] = Field(default_factory=list)
    sections: list[Section] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)     # {section_count, unit_count, type_counts, timings_ms}
    provider: dict = Field(default_factory=dict)  # {embedding_provider, embedding_dim, enrich_model}


Section.model_rebuild()


def iter_units(manifest: DocumentManifest) -> list[SemanticUnit]:
    """Flatten the tree in reading order. THE canonical way to get a doc's units."""
    out: list[SemanticUnit] = []

    def walk(s: Section):
        out.extend(s.units)
        for c in s.children:
            walk(c)

    for s in manifest.sections:
        walk(s)
    return sorted(out, key=lambda u: u.order_index)
