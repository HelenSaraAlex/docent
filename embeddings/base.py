"""FROZEN protocol — embedding provider (contract §6). Owner: M2.

Embedding dimension is fixed per Chroma collection: switching providers requires
a fresh collection (design doc §6). Do not hot-swap mid-index — the provider and
its dim are recorded in `manifest.provider` so a mismatch is at least detectable.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Protocol

from backend.config import settings
from backend.models.core import SemanticUnit

log = logging.getLogger(__name__)


class EmbeddingProvider(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def embed_text(u: SemanticUnit) -> str:
    """FROZEN decision (M2 doc P1): heading + summary + content.

    Heading and summary meaningfully boost retrieval quality (design doc §3.4),
    which is why enrichment must run BEFORE embedding in the pipeline.
    """
    parts = [u.heading, u.summary, u.content]
    return "\n".join(p for p in parts if p)


_ALIASES = {
    "sentence_transformers": "sentence_transformers",
    "sentence-transformers": "sentence_transformers",
    "sentencetransformers": "sentence_transformers",
    "st": "sentence_transformers",
    "local": "sentence_transformers",
}


@lru_cache(maxsize=1)
def get_provider() -> EmbeddingProvider:
    """Reads config; cached singleton.

    The model load costs 3-8s, so this is called once at app startup (see
    backend/app.py's lifespan) rather than letting the first user request pay for it.
    """
    raw = (settings.embedding_provider or "").strip().lower()
    if _ALIASES.get(raw) != "sentence_transformers":
        raise ValueError(
            f"unknown EMBEDDING_PROVIDER={settings.embedding_provider!r}; "
            f"supported: {sorted(set(_ALIASES))}"
        )
    # Imported lazily so `import embeddings.base` works without torch installed.
    from embeddings.sentence_transformers_provider import SentenceTransformersProvider

    p = SentenceTransformersProvider(settings.embedding_model)
    log.info("[embeddings] provider=%s model=%s dim=%d", p.name, settings.embedding_model, p.dim)
    return p
