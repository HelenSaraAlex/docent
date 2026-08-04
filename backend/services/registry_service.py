"""Skill registry read path — owner: M1 (Day 2). STUB.

`stale` is computed at read time: metadata.source_checksum != manifest.checksum
(False if the manifest is gone).
"""
from __future__ import annotations


def list_skills() -> list[dict]:
    raise NotImplementedError("M1: registry_service.list_skills")


def search(q: str, top_k: int = 10) -> list[dict]:
    raise NotImplementedError("M1: registry_service.search")


def load_skill(domain: str) -> dict:
    """-> {skill_md, metadata}"""
    raise NotImplementedError("M1: registry_service.load_skill")
