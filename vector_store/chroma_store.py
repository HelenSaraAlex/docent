"""Stage 5: ChromaDB adapter — owner: M2. STUB.

Collection "semantic_units", metadata={"hnsw:space": "cosine"}.
Metadata keys are FROZEN in contract §6.1 — M3 and M4 filter on them, so any
drift makes their code silently return nothing. Chroma rejects None and lists:
coerce every value to str/int/float/bool. score = 1 - distance.
"""
from __future__ import annotations

from vector_store.base import DocMeta, Hit
from backend.models.core import SemanticUnit

COLLECTION_NAME = "semantic_units"


class ChromaStore:
    def upsert(self, units: list[SemanticUnit], embeddings: list[list[float]],
               doc_meta: DocMeta) -> None:
        raise NotImplementedError("M2: vector_store/chroma_store.upsert")

    def query(self, embedding: list[float], top_n: int = 20,
              where: dict | None = None) -> list[Hit]:
        raise NotImplementedError("M2: vector_store/chroma_store.query")

    def delete(self, unit_ids: list[str]) -> None:
        raise NotImplementedError("M2: vector_store/chroma_store.delete")

    def list_unit_ids(self, document_id: str) -> list[str]:
        raise NotImplementedError("M2: vector_store/chroma_store.list_unit_ids")
