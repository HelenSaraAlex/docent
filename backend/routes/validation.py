"""validation routes — owner: M3. Thin adapter (contract §14).

Endpoint and response shape are frozen in contract §8 / §8.3.

DIRECTION: rules_document_id is the checklist we read rules FROM;
checked_document_id is the policy we retrieve evidence from and judge.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services import manifest_store, validation_service

log = logging.getLogger(__name__)

router = APIRouter(tags=["validation"])


class ValidateRequest(BaseModel):
    rules_document_id: str = Field(min_length=1)
    checked_document_id: str = Field(min_length=1)
    max_rules: int = Field(default=20, ge=1, le=20)


@router.post("/validate")
def post_validate(body: ValidateRequest) -> dict:
    # 404 names WHICH document is missing — "not found" alone costs M4 ten minutes.
    for label, doc_id in (("rules_document_id", body.rules_document_id),
                          ("checked_document_id", body.checked_document_id)):
        if not manifest_store.exists(doc_id):
            raise HTTPException(404, f"no ingested document for {label}={doc_id}")
    try:
        return validation_service.validate(body.rules_document_id,
                                          body.checked_document_id,
                                          body.max_rules)
    except Exception as e:      # noqa: BLE001 — §8's error convention: {"detail": "..."}
        log.exception("[validate] failed")
        raise HTTPException(500, f"{type(e).__name__}: {e}") from e
