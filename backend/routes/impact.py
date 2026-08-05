"""impact routes — owner: B. Thin adapter, same shape discipline as validation.py.

DIRECTION: base_document_id is the new/updated document we read change units FROM;
target_kb is the knowledge base (a published knowledge skill) we retrieve evidence from
and judge. `target_document_id` is the pre-KB single-document form, still accepted so
older clients and the fixtures keep working.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from backend.services import impact_service, kb_service, manifest_store

log = logging.getLogger(__name__)

router = APIRouter(tags=["impact"])


class ImpactRequest(BaseModel):
    base_document_id: str = Field(min_length=1)
    # Exactly one of these two. `target_kb` is the knowledge skill's domain slug.
    target_kb: str | None = None
    target_document_id: str | None = None
    max_units: int = Field(default=20, ge=1, le=20)
    # Optional hand-off from a source refresh (12_MEM_B.MD §19 north-star flow):
    # the specific unit ids a Confluence sync detected as changed. When present,
    # this IS the delta and select_changes() never falls back to a full scan.
    changed_unit_ids: list[str] | None = None

    @model_validator(mode="after")
    def _one_target(self):
        # A 422 here beats a 500 three layers down, and the message names both spellings
        # because the KB form is new and the old one is still in the fixtures.
        if not (self.target_kb or self.target_document_id):
            raise ValueError("provide target_kb (a knowledge base) or target_document_id")
        return self


@router.post("/impact")
def post_impact(body: ImpactRequest) -> dict:
    # 404 names WHICH input is missing — same discipline as /validate.
    if not manifest_store.exists(body.base_document_id):
        raise HTTPException(
            404, f"no ingested document for base_document_id={body.base_document_id}")
    if body.target_document_id and not body.target_kb \
            and not manifest_store.exists(body.target_document_id):
        raise HTTPException(
            404, f"no ingested document for target_document_id={body.target_document_id}")
    try:
        return impact_service.analyze_impact(
            body.base_document_id, body.target_document_id,
            body.max_units, body.changed_unit_ids, target_kb=body.target_kb)
    except kb_service.KnowledgeBaseError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:      # noqa: BLE001 — §8's error convention: {"detail": "..."}
        log.exception("[impact] failed")
        raise HTTPException(500, f"{type(e).__name__}: {e}") from e
