"""/api/registry/* — owner: M1 (Day 2) / Member A (phase 2).

Thin adapters only (contract §14): validate input, call a service, shape the
response. Read shapes are frozen in contract §8.1/§8.4; the write surface is frozen in
10_INT_2.MD §5.2. Every entry carries `stale`, computed at read time, and search results
carry an extra `score`.

Error convention: non-2xx returns {"detail": "human readable message"} — M4
renders `detail` directly. 409 means "that domain is already published".
"""
from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.services import registry_service, skill_service

log = logging.getLogger(__name__)

router = APIRouter(tags=["registry"])


class SkillCreate(BaseModel):
    domain: str
    name: str
    description: str = ""
    skill_md: str = ""
    type: Literal["capability", "knowledge"] = "capability"
    tags: list[str] = []
    audience: list[str] = ["all"]
    requires_tools: list[str] = []
    operates_on: list[str] = []


class SkillPatch(BaseModel):
    """Every field optional: absent means "leave it alone", not "clear it"."""
    name: str | None = None
    description: str | None = None
    skill_md: str | None = None
    tags: list[str] | None = None
    audience: list[str] | None = None
    requires_tools: list[str] | None = None
    operates_on: list[str] | None = None


@router.get("/registry/skills")
def list_skills(audience: str | None = Query(None, description="only skills this role may see"),
                type: str | None = Query(None, description="knowledge | capability")):
    return registry_service.list_skills(audience=audience, type=type)


# Declared before /registry/skills/{domain} for readability; the paths don't collide.
@router.get("/registry/search")
def search(q: str = Query("", description="keyword query"),
           top_k: int = Query(10, ge=1, le=100),
           audience: str | None = Query(None, description="only skills this role may see")):
    return registry_service.search(q, top_k=top_k, audience=audience)


@router.get("/registry/skills/{domain}")
def load_skill(domain: str):
    try:
        return registry_service.load_skill(domain)
    except FileNotFoundError as e:
        raise HTTPException(404, f"No published skill for domain {domain}") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/registry/skills")
def create_skill(body: SkillCreate):
    try:
        return skill_service.create_or_update(body.domain, body.model_dump(), allow_create=True)
    except ValueError as e:
        raise HTTPException(409 if str(e).startswith("exists:") else 400, str(e)) from e


@router.put("/registry/skills/{domain}")
def update_skill(domain: str, body: SkillPatch):
    try:
        return skill_service.create_or_update(domain, body.model_dump(exclude_none=True),
                                              allow_create=False)
    except FileNotFoundError as e:
        raise HTTPException(404, f"No published skill for domain {domain}") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.delete("/registry/skills/{domain}")
def delete_skill(domain: str):
    try:
        return skill_service.delete(domain)
    except FileNotFoundError as e:
        raise HTTPException(404, f"No published skill for domain {domain}") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
