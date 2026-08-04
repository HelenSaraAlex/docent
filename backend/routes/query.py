"""query routes — owner: M3. Thin adapter (contract §14): validate, call, return.

Endpoint and response shape are frozen in contract §8 / §8.2.

NOTE the nesting: the request carries `filters.content_type` (a list), NOT a flat
`content_types`. This is the single most likely M3<->M4 integration bug — verify
against data/fixtures/api/query.json before changing anything here.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services import query_service

log = logging.getLogger(__name__)

router = APIRouter(tags=["query"])


class QueryFilters(BaseModel):
    content_type: list[str] | None = None


class QueryRequest(BaseModel):
    question: str = Field(min_length=3)
    document_id: str | None = None
    filters: QueryFilters | None = None
    top_k: int = Field(default=5, ge=1, le=20)


@router.post("/query")
def post_query(body: QueryRequest) -> dict:
    try:
        return query_service.query(
            body.question,
            body.document_id,
            body.filters.content_type if body.filters else None,
            body.top_k,
        )
    except Exception as e:      # noqa: BLE001 — §8's error convention: {"detail": "..."}
        log.exception("[query] failed")
        raise HTTPException(500, f"{type(e).__name__}: {e}") from e
