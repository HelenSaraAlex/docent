"""Read/write registry/skills/<domain>/{SKILL.md, metadata.json} — owner: M1 (Day 2). STUB.

Folder convention encodes skill type (design doc §9.3):
  skills/<domain>/            knowledge skills (auto-generated from a document)
  skills/workflows/<name>/    capability skills (procedures over the MCP tools)
"""
from __future__ import annotations


def write_skill(domain: str, skill_md: str, metadata: dict) -> str:
    """-> path written"""
    raise NotImplementedError("M1: registry/store.write_skill")


def read_skill(domain: str) -> dict:
    """-> {skill_md, metadata}"""
    raise NotImplementedError("M1: registry/store.read_skill")


def list_metadata() -> list[dict]:
    raise NotImplementedError("M1: registry/store.list_metadata")
