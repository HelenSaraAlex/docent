"""Stage 4b: batched Claude enrichment — owner: M2. STUB.

Fills content_type/summary/keywords. Cache-first on content_hash
(data/cache/enrich/{content_hash}.json), batches of settings.enrich_batch_size,
ThreadPoolExecutor(max_workers=4), parsed with llm.claude_client.extract_json.

NEVER RAISES (contract §6): a failed batch degrades units to Overview + empty
summary and logs. A doc with 90% typed units is fine on stage; a 500 is not.
"""
from __future__ import annotations

from backend.models.core import SemanticUnit


def enrich_units(units: list[SemanticUnit]) -> list[SemanticUnit]:
    raise NotImplementedError("M2: enrichment/enricher.enrich_units")
