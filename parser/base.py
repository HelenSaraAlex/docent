"""Parser entry point + extractor protocol — owner: M1.

Stages 1-3 of the ingestion pipeline: extract -> structure -> segment.
Signature is FROZEN (contract §6) — M2 calls parse_document() and nothing else.

Extractors are imported tolerantly: if `markdown-it-py` is missing, the Markdown path
disappears and PDF still works (and vice versa). A format that failed to load raises the
same `ValueError` as an unknown extension, which M2 maps to HTTP 400.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Protocol

from backend.models.core import Block, DocumentManifest
from parser.segmenter import segment_tree
from parser.structurer import build_tree

log = logging.getLogger(__name__)

StageFn = Callable[[str, float], None]     # (stage_name, progress) -> None


class Extractor(Protocol):
    format: str

    def extract(self, path: str) -> list[Block]: ...


def _load_extractors() -> dict[str, Extractor]:
    out: dict[str, Extractor] = {}
    try:
        from parser.pdf_parser import PdfExtractor
        out[".pdf"] = PdfExtractor()
    except Exception as e:      # noqa: BLE001 — PyMuPDF missing shouldn't kill the import
        log.warning("[parser] PDF extractor unavailable: %s: %s", type(e).__name__, e)
    try:
        from parser.markdown_parser import MarkdownExtractor
        md = MarkdownExtractor()
        out[".md"] = md
        out[".markdown"] = md
    except Exception as e:      # noqa: BLE001
        log.warning("[parser] Markdown extractor unavailable: %s: %s", type(e).__name__, e)
    return out


EXTRACTORS: dict[str, Extractor] = _load_extractors()


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    ext = Path(path).suffix.lower()
    if ext not in EXTRACTORS:
        raise ValueError(f"Unsupported format: {ext or '(none)'} "
                         f"(supported: {', '.join(sorted(EXTRACTORS)) or 'none loaded'})")

    _stage(on_stage, "extracting", 0.10)
    blocks = EXTRACTORS[ext].extract(path)

    _stage(on_stage, "structuring", 0.25)
    sections, block_map = build_tree(blocks, document_id)

    _stage(on_stage, "segmenting", 0.35)
    unit_count = segment_tree(sections, block_map, document_id)

    log.info("[parser] document_id=%s blocks=%d sections=%d units=%d",
             document_id, len(blocks), _count_sections(sections), unit_count)

    # checksum and title MUST be set here — M1's stale badge and M2's list_documents()
    # both read them, and this is the only place the manifest is constructed.
    return DocumentManifest(
        id=document_id, title=title, checksum=checksum, domain=domain,
        source_format=ext.lstrip("."), created_at=utcnow_iso(), sections=sections)
    # stats + provider + relationships are filled by M2 in ingest()


def _stage(cb: Optional[StageFn], name: str, pct: float) -> None:
    if cb:
        try:
            cb(name, pct)
        except Exception:       # noqa: BLE001 — a status-file failure must never lose a parse
            log.warning("on_stage callback failed", exc_info=True)


def _count_sections(sections: list) -> int:
    return sum(1 + _count_sections(s.children) for s in sections)
