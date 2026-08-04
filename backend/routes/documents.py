"""/api/documents/* — owner: M2.

Thin adapters only (contract §14): validate input, call a service, shape the
response. Shapes are frozen in contract §8.1 and every one of them has a
`data/fixtures/api/*.json` counterpart that acts as the contract test.

Error convention: non-2xx returns {"detail": "human readable message"} — M4
renders `detail` directly.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile
from pydantic import BaseModel

from backend.models.core import Relationship
from backend.services import ingestion_service

log = logging.getLogger(__name__)

router = APIRouter(tags=["documents"])


class IngestRequest(BaseModel):
    domain: str | None = None
    relationships: list[Relationship] | None = None


@router.post("/documents/upload")
async def upload(file: UploadFile = File(...)):
    name = file.filename or ""
    if not name.lower().endswith((".pdf", ".md", ".markdown")):
        raise HTTPException(400, "Only PDF and Markdown are supported")
    data = await file.read()
    if not data:
        raise HTTPException(400, "Uploaded file is empty")
    try:
        return ingestion_service.upload(data, name)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/documents/{doc_id}/ingest")
def ingest(doc_id: str, body: IngestRequest, bg: BackgroundTasks):
    if not ingestion_service.upload_exists(doc_id):
        raise HTTPException(404, "Unknown document_id")
    # Set `queued` synchronously: M4 starts polling immediately, and a 404 on the
    # first poll makes their UI show an error for a perfectly healthy ingest.
    ingestion_service.set_stage(doc_id, "queued", 0.0)
    bg.add_task(ingestion_service.ingest, doc_id, body.domain or "general",
                [r.model_dump() for r in (body.relationships or [])])
    return {"document_id": doc_id, "stage": "queued"}


@router.get("/documents/{doc_id}/status")
def status(doc_id: str):
    try:
        return ingestion_service.get_status(doc_id)
    except FileNotFoundError as e:
        raise HTTPException(404, "Unknown document_id") from e


@router.get("/documents")
def list_documents():
    return ingestion_service.list_documents()


@router.get("/documents/{doc_id}/sections")
def sections(doc_id: str):
    try:
        return ingestion_service.get_sections(doc_id)
    except FileNotFoundError as e:
        raise HTTPException(404, "Unknown document_id") from e


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: str):
    return ingestion_service.delete_document(doc_id)
