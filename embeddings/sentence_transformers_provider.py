"""DEFAULT local provider (all-MiniLM-L6-v2, 384-dim). Owner: M2.

Zero cost, offline, fast (design doc §6). Two non-negotiables:

- `normalize_embeddings=True` — makes cosine == dot product and keeps M3's
  scores in a sane 0-1 range for the UI.
- load the model ONCE — it is 3-8s and ~90MB; `embeddings.base.get_provider()`
  caches the instance.

Never call `embed()` once per unit in a loop: pass the whole list and let
sentence-transformers batch internally.
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

BATCH_SIZE = 32


class SentenceTransformersProvider:
    name = "sentence_transformers"

    def __init__(self, model_name: str):
        # Lazy import keeps the module importable on a machine without torch.
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self._m = SentenceTransformer(model_name)
        self.dim: int = int(self._m.get_sentence_embedding_dimension())

    def embed(self, texts: list[str]) -> list[list[float]]:
        texts = list(texts)
        if not texts:
            return []
        vecs = self._m.encode(
            texts,
            batch_size=BATCH_SIZE,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [[float(x) for x in row] for row in vecs]

    def __repr__(self) -> str:  # pragma: no cover — debugging aid
        return f"SentenceTransformersProvider(model={self.model_name!r}, dim={self.dim})"
