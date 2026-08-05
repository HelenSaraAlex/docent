"""/api/kbs — owner: B. Thin adapter over kb_service (contract §14 discipline).

A knowledge base is a published knowledge skill; these routes exist so the UI's KB
picker and the impact request never have to know how membership is computed.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from backend.services import kb_service

log = logging.getLogger(__name__)

router = APIRouter(tags=["kbs"])


@router.get("/kbs")
def list_kbs() -> list[dict]:
    return kb_service.list_kbs()


@router.get("/kbs/{domain}")
def get_kb(domain: str) -> dict:
    try:
        return kb_service.resolve(domain)
    except kb_service.KnowledgeBaseError as e:
        raise HTTPException(404, str(e)) from e
    except Exception as e:      # noqa: BLE001 — §8's error convention
        log.exception("[kb] resolve failed")
        raise HTTPException(500, f"{type(e).__name__}: {e}") from e
