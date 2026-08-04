"""SKILL.md synthesis, map-reduce over sections — owner: M1 (Day 2). STUB.

Map: digest each top-level section into concepts/rules/examples.
Reduce: feed the digests + templates/skill.md.j2 to Claude for the final SKILL.md.

Fixed skill sections (design doc §10.1): Domain Overview · Key Concepts ·
Terminology · Workflows · Constraints & Validation Rules · Examples ·
Best Practices · Common Mistakes · References.

Content types map naturally: Definition->Terminology,
ValidationRule/Exception->Constraints, Warning->Common Mistakes, Example->Examples.
Writes YAML frontmatter (name, description, domain, type: knowledge) so the output
is a valid, Claude-loadable skill.
"""
from __future__ import annotations

from backend.models.core import DocumentManifest


def generate_skill_md(manifest: DocumentManifest, domain: str) -> tuple[str, dict]:
    """-> (skill_md, {concept_count, token_usage})"""
    raise NotImplementedError("M1: skill_generator/generator.generate_skill_md")
