"""Parser entry point + extractor protocol — owner: M1. STUB.

Stages 1-3 of the ingestion pipeline: extract -> structure -> segment.
Signature is FROZEN (contract §6) — M2 calls parse_document() and nothing else.
"""
from __future__ import annotations
from typing import Callable, Optional, Protocol

from backend.models.core import Block, DocumentManifest

StageFn = Callable[[str, float], None]     # (stage_name, progress) -> None


class Extractor(Protocol):
    format: str

    def extract(self, path: str) -> list[Block]: ...


def parse_document(path: str, document_id: str, title: str, checksum: str,
                   domain: str = "general",
                   on_stage: Optional[StageFn] = None) -> DocumentManifest:
    """THE single entry point M2 calls. extract -> structure -> segment.

    Calls on_stage("extracting", 0.10), on_stage("structuring", 0.25),
    on_stage("segmenting", 0.35) if provided — that is how M2's status file
    reports stages 1-3. Never raises from on_stage.

    Sets id/title/checksum/domain/source_format/created_at on the returned manifest.
    Returns a manifest with sections+units populated; content_type left as OVERVIEW.
    Raises ValueError on unsupported file extension (M2 maps that to HTTP 400).
    """
    raise NotImplementedError("M1: parser/base.parse_document")
