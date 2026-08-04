"""FROZEN protocol — vector store (contract §6). Owner: M2. STUB."""
from __future__ import annotations
from typing import Protocol, TypedDict

from pydantic import BaseModel

from backend.models.core import SemanticUnit


class Hit(BaseModel):
    unit_id: str
    content: str
    metadata: dict
    score: float        # similarity, higher = better. NOT distance.


DocMeta = TypedDict("DocMeta", {"title": str, "domain": str, "source_format": str})
# exactly these three keys, all required, all non-empty strings


class VectorStore(Protocol):
    def upsert(self, units: list[SemanticUnit], embeddings: list[list[float]],
               doc_meta: DocMeta) -> None: ...

    def query(self, embedding: list[float], top_n: int = 20,
              where: dict | None = None) -> list[Hit]: ...

    def delete(self, unit_ids: list[str]) -> None: ...

    def list_unit_ids(self, document_id: str) -> list[str]: ...


def get_store() -> VectorStore:
    raise NotImplementedError("M2: vector_store/base.get_store")
