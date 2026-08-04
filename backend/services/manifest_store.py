"""FROZEN signatures — manifest persistence (integration contract §6). Owner: M1.

Chroma is the search index; the manifest is the structural source of truth
(design doc §9.2). One JSON file per document at data/manifests/{id}.json.
"""
from __future__ import annotations
import json
import logging
import os
from pathlib import Path

from backend.config import settings
from backend.models.core import DocumentManifest

log = logging.getLogger(__name__)


def _path(document_id: str) -> Path:
    return settings.manifests_dir / f"{document_id}.json"


def write(m: DocumentManifest) -> None:
    """Atomic write so a crash mid-write never leaves a half-parsed manifest."""
    settings.manifests_dir.mkdir(parents=True, exist_ok=True)
    dest = _path(m.id)
    tmp = dest.with_suffix(".json.tmp")
    tmp.write_text(m.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, dest)
    log.info("[manifest] wrote document_id=%s units=%s", m.id, m.stats.get("unit_count"))


def read(document_id: str) -> DocumentManifest:
    """Raises FileNotFoundError if the manifest does not exist."""
    p = _path(document_id)
    if not p.exists():
        raise FileNotFoundError(f"no manifest for document_id={document_id}")
    return DocumentManifest.model_validate_json(p.read_text(encoding="utf-8"))


def exists(document_id: str) -> bool:
    return _path(document_id).exists()


def list_all() -> list[DocumentManifest]:
    """Every manifest on disk, newest first. Corrupt files are skipped, not raised."""
    out: list[DocumentManifest] = []
    if not settings.manifests_dir.exists():
        return out
    for p in sorted(settings.manifests_dir.glob("*.json")):
        try:
            out.append(DocumentManifest.model_validate_json(p.read_text(encoding="utf-8")))
        except Exception as e:      # noqa: BLE001 — one bad file must not blank the list
            log.warning("[manifest] skipping unreadable %s: %s", p.name, e)
    return sorted(out, key=lambda m: m.created_at, reverse=True)


def delete(document_id: str) -> None:
    _path(document_id).unlink(missing_ok=True)
