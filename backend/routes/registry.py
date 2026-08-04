"""/api/registry/* — owner: M1 (Day 2).

Thin adapters only (contract §14): validate input, call a service, shape the
response. Shapes are frozen in contract §8.1/§8.4 — every entry carries `stale`,
computed at read time, and search results carry an extra `score`.

Error convention: non-2xx returns {"detail": "human readable message"} — M4
renders `detail` directly.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query

from backend.services import registry_service

log = logging.getLogger(__name__)

router = APIRouter(tags=["registry"])


@router.get("/registry/skills")
def list_skills():
    return registry_service.list_skills()


# Declared before /registry/skills/{domain} for readability; the paths don't collide.
@router.get("/registry/search")
def search(q: str = Query("", description="keyword query"),
           top_k: int = Query(10, ge=1, le=100)):
    return registry_service.search(q, top_k=top_k)


@router.get("/registry/skills/{domain}")
def load_skill(domain: str):
    try:
        return registry_service.load_skill(domain)
    except FileNotFoundError as e:
        raise HTTPException(404, f"No published skill for domain {domain}") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
