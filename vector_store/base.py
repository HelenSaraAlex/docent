"""FROZEN protocol — vector store (contract §6). Owner: M2."""
from __future__ import annotations

from functools import lru_cache
from typing import Protocol, TypedDict

from pydantic import BaseModel

from backend.models.core import SemanticUnit


class Hit(BaseModel):
    unit_id: str
    content: str
    metadata: dict
    score: float        # SIMILARITY, higher = better. Never a raw distance.


DocMeta = TypedDict("DocMeta", {"title": str, "domain": str, "source_format": str})
# exactly these three keys, all required, all non-empty strings


class VectorStore(Protocol):
    def upsert(self, units: list[SemanticUnit], embeddings: list[list[float]],
               doc_meta: DocMeta) -> None: ...

    def query(self, embedding: list[float], top_n: int = 20,
              where: dict | None = None) -> list[Hit]: ...

    def delete(self, unit_ids: list[str]) -> None: ...

    def list_unit_ids(self, document_id: str) -> list[str]: ...


@lru_cache(maxsize=1)
def get_store() -> VectorStore:
    """Cached singleton. Chroma's PersistentClient is cheap but not free."""
    from vector_store.chroma_store import ChromaStore

    return ChromaStore()
