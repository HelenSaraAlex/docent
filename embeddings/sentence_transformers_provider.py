"""DEFAULT local provider (all-MiniLM-L6-v2, 384-dim) — owner: M2. STUB.

normalize_embeddings=True is NOT optional: it makes cosine == dot product and
keeps M3's scores in a sane 0-1 range for the UI. Load the model once.
"""
from __future__ import annotations


class SentenceTransformersProvider:
    name = "sentence_transformers"

    def __init__(self, model_name: str):
        raise NotImplementedError("M2: embeddings/sentence_transformers_provider")

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError("M2: embeddings/sentence_transformers_provider.embed")
