"""FROZEN — ID rules (integration contract §5). Owner: M1.

Why structural: the same slot keeps its unit_id across re-ingests, so a §17 update
is a diff, not a rebuild. content_hash is normalized on whitespace so trivial
reflows don't invalidate the enrichment cache.

Fixture ids (fixsample001 / aaa111 / bbb222) are literal and exempt — doc_id()
applies to real uploads only.
"""
import hashlib


def sha256_file(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def doc_id(checksum: str) -> str:
    return checksum[:12]


def unit_id(document_id: str, section_path: str, ordinal: int) -> str:
    return hashlib.sha1(f"{document_id}|{section_path}|{ordinal}".encode()).hexdigest()[:16]


def section_id(document_id: str, path: str) -> str:
    return hashlib.sha1(f"{document_id}|{path}".encode()).hexdigest()[:16]


def content_hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:16]
