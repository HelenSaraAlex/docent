"""Stage 5: ChromaDB adapter. Owner: M2.

Collection `semantic_units`, cosine space. Metadata keys are FROZEN in contract
§6.1 — M3 filters and M4 renders on them, so any drift makes their code silently
return nothing.

Two failure modes this file exists to prevent:

- **Chroma rejects None and lists in metadata.** One `None` slipping through
  throws at upsert time and takes down the whole ingest, so `_meta()` coerces
  every value to str/int/float/bool.
- **score must be similarity, not distance.** `score = 1 - distance`; if you
  return raw distance, M3's ranking silently inverts.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from backend.config import settings
from backend.models.core import SemanticUnit
from vector_store.base import DocMeta, Hit

log = logging.getLogger(__name__)

COLLECTION_NAME = "semantic_units"
CHUNK = 500                     # ids per upsert/delete call


@lru_cache(maxsize=1)
def get_collection():
    """Persistent collection, created on first use. Cached — one client per process."""
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    path = Path(settings.chroma_dir)
    path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(
        path=str(path),
        settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
    )
    return client.get_or_create_collection(COLLECTION_NAME, metadata={"hnsw:space": "cosine"})


def _s(v) -> str:
    return "" if v is None else str(v)


def _meta(u: SemanticUnit, doc_meta: DocMeta) -> dict:
    """Contract §6.1, exactly. Every value coerced to str/int/float/bool."""
    return {
        "document_id": _s(u.document_id),
        "document_title": _s(doc_meta.get("title")),
        "domain": _s(doc_meta.get("domain")),
        "source_format": _s(doc_meta.get("source_format")),
        "section_id": _s(u.section_id),
        "section_path": _s(u.section_path),
        "heading": _s(u.heading),
        "content_type": u.content_type.value,
        "summary": _s(u.summary),
        "keywords": "|".join(str(k) for k in (u.keywords or [])),
        "order_index": int(u.order_index or 0),
        "token_count": int(u.token_count or 0),
        "content_hash": _s(u.content_hash),
        "page": int(u.page or 0),
    }


def _clean_where(where: dict | None) -> dict | None:
    """Chroma rejects an empty `where` dict — normalize it away."""
    return where if where else None


class ChromaStore:
    def upsert(self, units: list[SemanticUnit], embeddings: list[list[float]],
               doc_meta: DocMeta) -> None:
        if not units:
            return
        if len(units) != len(embeddings):
            raise ValueError(f"upsert length mismatch: {len(units)} units, {len(embeddings)} embeddings")
        missing = {"title", "domain", "source_format"} - set(doc_meta)
        if missing:
            raise ValueError(f"doc_meta missing required keys: {sorted(missing)}")

        coll = get_collection()
        for i in range(0, len(units), CHUNK):
            batch = units[i:i + CHUNK]
            coll.upsert(
                ids=[u.id for u in batch],
                embeddings=embeddings[i:i + CHUNK],
                documents=[u.content for u in batch],       # verbatim citation text
                metadatas=[_meta(u, doc_meta) for u in batch],
            )
        log.info("[chroma] upserted %d units document_id=%s", len(units), units[0].document_id)

    def query(self, embedding: list[float], top_n: int = 20,
              where: dict | None = None) -> list[Hit]:
        coll = get_collection()
        res = coll.query(
            query_embeddings=[list(embedding)],
            n_results=max(1, int(top_n)),
            where=_clean_where(where),
            include=["documents", "metadatas", "distances"],
        )
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        hits = [
            Hit(
                unit_id=uid,
                content=docs[i] if i < len(docs) and docs[i] is not None else "",
                metadata=dict(metas[i]) if i < len(metas) and metas[i] else {},
                # cosine distance -> similarity. Embeddings are normalized, so this
                # lands in 0-1 for any realistic text pair.
                score=float(1.0 - float(dists[i])) if i < len(dists) else 0.0,
            )
            for i, uid in enumerate(ids)
        ]
        return sorted(hits, key=lambda h: h.score, reverse=True)

    def delete(self, unit_ids: list[str]) -> None:
        ids = [i for i in (unit_ids or []) if i]
        if not ids:
            return
        coll = get_collection()
        for i in range(0, len(ids), CHUNK):
            coll.delete(ids=ids[i:i + CHUNK])
        log.info("[chroma] deleted %d units", len(ids))

    def list_unit_ids(self, document_id: str) -> list[str]:
        """Every unit id currently stored for a document — the §17.1 reconcile diff needs it."""
        coll = get_collection()
        try:
            got = coll.get(where={"document_id": document_id}, include=[])
        except Exception:       # noqa: BLE001 — older/newer chromadb disagree on include=[]
            got = coll.get(where={"document_id": document_id})
        return list(got.get("ids") or [])

    def count(self, document_id: str | None = None) -> int:
        """Not part of the frozen protocol — a debugging convenience for scripts."""
        coll = get_collection()
        if document_id is None:
            return int(coll.count())
        return len(self.list_unit_ids(document_id))
