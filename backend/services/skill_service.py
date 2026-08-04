"""SKILL.md generation + publishing — owner: M1 (Day 2). STUB.

Shapes frozen in contract §8.4. publish() ALWAYS overwrites type ("knowledge"),
domain, source_document, source_checksum (read from the manifest), created_at and
version; the client supplies only {name, description, tags}.
"""
from __future__ import annotations


def generate(document_id: str, domain: str) -> dict:
    """-> {skill_md, domain, stats: {unit_count, section_count, token_usage}}"""
    raise NotImplementedError("M1: skill_service.generate")


def publish(document_id: str, domain: str, skill_md: str, metadata: dict) -> dict:
    """-> {path, metadata}"""
    raise NotImplementedError("M1: skill_service.publish")
