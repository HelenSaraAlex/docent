"""embed -> search -> rerank -> grounded answer — owner: M3. STUB.

Response shape is FROZEN in contract §8.2 (it drives Tab 1). Grounding guardrail:
the system prompt instructs Claude to answer ONLY from the provided units and say
"Not found in the provided document." otherwise — that is what makes the demo's
citations trustworthy. Set timing_ms.degraded=true when the cross-encoder is off
and the pipeline fell back to cosine ordering (cut-line #3).
"""
from __future__ import annotations


def query(question: str, document_id: str | None = None,
          content_types: list[str] | None = None, top_k: int = 5) -> dict:
    raise NotImplementedError("M3: query_service.query")
