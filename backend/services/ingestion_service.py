"""The write path: upload -> parse -> enrich -> embed -> reconcile — owner: M2. STUB.

Frozen signatures: contract §7. Status file at data/status/{document_id}.json
written after EVERY stage transition (M4's progress bar and your only debugger).
Stages: queued 0.0 · extracting 0.10 · structuring 0.25 · segmenting 0.35 ·
enriching 0.40->0.75 · embedding 0.80 · storing 0.92 · done 1.0 · error.

Never let an exception escape a BackgroundTask — catch all, write stage=error.
"""
from __future__ import annotations

from backend.models.core import DocumentManifest


def upload(file_bytes: bytes, filename: str) -> dict:
    """-> {document_id, filename, checksum, already_ingested}.

    ALSO writes data/uploads/{document_id}.meta.json — load-bearing: the only
    route by which filename/title/checksum reach the manifest (contract §7).
    """
    raise NotImplementedError("M2: ingestion_service.upload")


def upload_exists(document_id: str) -> bool:
    """Public helper — backend/routes/documents.py needs it for its 404 check."""
    raise NotImplementedError("M2: ingestion_service.upload_exists")


def set_stage(document_id: str, stage: str, progress: float,
              unit_count: int = 0, error: str | None = None) -> None:
    """Public helper — the route sets `queued` synchronously before returning."""
    raise NotImplementedError("M2: ingestion_service.set_stage")


def ingest(document_id: str, domain: str = "general",
           relationships: list[dict] | None = None) -> None:
    """Long-running; runs in BackgroundTasks."""
    raise NotImplementedError("M2: ingestion_service.ingest")


def reconcile(document_id: str, units: list, vectors: dict,
              doc_meta: dict, prior_hashes: dict) -> None:
    """Design doc §17.1 diff: insert/update/delete by structural unit_id.

    Unchanged slots are left alone — no empty-index window, maximal enrichment
    cache reuse, queries stay consistent mid-update.
    """
    raise NotImplementedError("M2: ingestion_service.reconcile")


def get_status(document_id: str) -> dict:
    raise NotImplementedError("M2: ingestion_service.get_status")


def list_documents() -> list[dict]:
    raise NotImplementedError("M2: ingestion_service.list_documents")


def get_sections(document_id: str) -> DocumentManifest:
    raise NotImplementedError("M2: ingestion_service.get_sections")


def delete_document(document_id: str) -> None:
    raise NotImplementedError("M2: ingestion_service.delete_document")
