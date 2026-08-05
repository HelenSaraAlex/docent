"""sources routes — owner: B. Thin adapter over sync_service (contract §5.4)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from backend.services import sync_service

log = logging.getLogger(__name__)

router = APIRouter(tags=["sources"])


class CreateSourceRequest(BaseModel):
    kind: str = Field(min_length=1)
    space: str = Field(min_length=1)
    label: str | None = None
    domain: str | None = None
    refresh_seconds: int = Field(default=0, ge=0)


class PatchSourceRequest(BaseModel):
    refresh_seconds: int | None = Field(default=None, ge=0)
    enabled: bool | None = None


@router.get("/sources")
def get_sources() -> list[dict]:
    return sync_service.list_sources()


@router.get("/sources/{source_id}")
def get_one(source_id: str) -> dict:
    try:
        return sync_service.get_source(source_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e


@router.post("/sources")
def post_source(body: CreateSourceRequest, background_tasks: BackgroundTasks) -> dict:
    try:
        source = sync_service.create_source(
            body.kind, body.space, body.label, body.domain, body.refresh_seconds)
    except NotImplementedError as e:
        raise HTTPException(501, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    # First sync is automatic — same "queued, poll for status" pattern as
    # documents/{id}/ingest, so the frontend polling code already exists.
    background_tasks.add_task(sync_service.sync, source["source_id"])
    return source


@router.post("/sources/{source_id}/sync")
def post_sync(source_id: str, background_tasks: BackgroundTasks) -> dict:
    try:
        sync_service.get_source(source_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    background_tasks.add_task(sync_service.sync, source_id)
    return {"source_id": source_id, "stage": "queued"}


@router.patch("/sources/{source_id}")
def patch_source(source_id: str, body: PatchSourceRequest) -> dict:
    try:
        return sync_service.patch_source(source_id, body.refresh_seconds, body.enabled)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e


@router.delete("/sources/{source_id}")
def delete_source(source_id: str) -> dict:
    try:
        return sync_service.delete_source(source_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
