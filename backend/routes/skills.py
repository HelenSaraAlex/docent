"""/api/skills/* — owner: M1 (Day 2).

Thin adapters only (contract §14): validate input, call a service, shape the
response. Shapes are frozen in contract §8.4.

Error convention: non-2xx returns {"detail": "human readable message"} — M4
renders `detail` directly.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services import skill_service

log = logging.getLogger(__name__)

router = APIRouter(tags=["skills"])


class GenerateRequest(BaseModel):
    document_id: str
    domain: str


class PublishRequest(BaseModel):
    document_id: str
    domain: str
    skill_md: str
    # The client supplies name/description/tags (+ concept_count) only; the service
    # overwrites everything else (contract §8.4 precedence rule).
    metadata: dict = Field(default_factory=dict)


@router.post("/skills/generate")
def generate(body: GenerateRequest):
    try:
        return skill_service.generate(body.document_id, body.domain)
    except FileNotFoundError as e:
        raise HTTPException(404, f"Unknown document_id {body.document_id}") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/skills/publish")
def publish(body: PublishRequest):
    try:
        return skill_service.publish(body.document_id, body.domain, body.skill_md, body.metadata)
    except FileNotFoundError as e:
        raise HTTPException(404, f"Unknown document_id {body.document_id}") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
