"""impact routes — owner: B. Thin adapter, same shape discipline as validation.py.

DIRECTION: base_document_id is the changed policy we read change units FROM;
target_document_id is the design/product KB we retrieve evidence from and judge.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services import impact_service, manifest_store

log = logging.getLogger(__name__)

router = APIRouter(tags=["impact"])


class ImpactRequest(BaseModel):
    base_document_id: str = Field(min_length=1)
    target_document_id: str = Field(min_length=1)
    max_units: int = Field(default=20, ge=1, le=20)
    # Optional hand-off from a source refresh (12_MEM_B.MD §19 north-star flow):
    # the specific unit ids a Confluence sync detected as changed. When present,
    # this IS the delta and select_changes() never falls back to a full scan.
    changed_unit_ids: list[str] | None = None


@router.post("/impact")
def post_impact(body: ImpactRequest) -> dict:
    # 404 names WHICH document is missing — same discipline as /validate.
    for label, doc_id in (("base_document_id", body.base_document_id),
                          ("target_document_id", body.target_document_id)):
        if not manifest_store.exists(doc_id):
            raise HTTPException(404, f"no ingested document for {label}={doc_id}")
    try:
        return impact_service.analyze_impact(
            body.base_document_id, body.target_document_id,
            body.max_units, body.changed_unit_ids)
    except Exception as e:      # noqa: BLE001 — §8's error convention: {"detail": "..."}
        log.exception("[impact] failed")
        raise HTTPException(500, f"{type(e).__name__}: {e}") from e
