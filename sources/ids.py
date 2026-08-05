"""Stable, content-independent source document ids (12_MEM_B.MD §P2). Owner: B.

The single most important line in this vertical. `ingestion_service.upload()`
derives `document_id` from the content checksum — a page whose body changes would
therefore arrive as a brand-new document on every edit, and the §17 unit diff
(the whole incremental-refresh story) would never fire. Deriving the id from
`kind:space:page_id` instead means the SAME page always maps to the SAME
document_id no matter how many times its body changes.
"""
from __future__ import annotations

from backend.models.ids import doc_id, sha256_file


def source_document_id(kind: str, space: str, page_id: str) -> str:
    return doc_id(sha256_file(f"{kind}:{space}:{page_id}".encode()))
