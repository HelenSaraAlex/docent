"""FROZEN protocol — embedding provider (contract §6). Owner: M2. STUB.

Embedding dimension is fixed per Chroma collection: switching providers requires
a fresh collection (design doc §6). Do not hot-swap mid-index.
"""
from __future__ import annotations
from typing import Protocol

from backend.models.core import SemanticUnit


class EmbeddingProvider(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def get_provider() -> EmbeddingProvider:
    """Reads config; cached singleton (model load is 3-8s)."""
    raise NotImplementedError("M2: embeddings/base.get_provider")


def embed_text(u: SemanticUnit) -> str:
    """FROZEN decision: heading + summary + content. Enrichment runs BEFORE embedding."""
    parts = [u.heading, u.summary, u.content]
    return "\n".join(p for p in parts if p)
