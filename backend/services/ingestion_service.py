"""The write path: upload -> parse -> enrich -> embed -> reconcile. Owner: M2.

Frozen signatures: contract §7. This is the only module in the system that writes
to the index.

Status lives at `data/status/{document_id}.json` and is rewritten after EVERY
stage transition — it is M4's progress bar and your only ingest debugger:

    queued 0.0 · extracting 0.10 · structuring 0.25 · segmenting 0.35 ·
    enriching 0.40->0.75 · embedding 0.80 · storing 0.92 · done 1.0 · error

The catch-all in `ingest()` is load-bearing: FastAPI swallows exceptions raised
inside a BackgroundTask, so without it a failed ingest leaves the UI pinned at
0.10 forever with no clue why.
"""
from __future__ import annotations

import json
import logging
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from backend.config import settings
from backend.models.core import DocumentManifest, Relationship, SemanticUnit, iter_units
from backend.models.ids import doc_id, sha256_file
from backend.services import manifest_store
from embeddings.base import embed_text, get_provider
from enrichment.enricher import enrich_units
from parser.base import parse_document
from vector_store.base import get_store

log = logging.getLogger(__name__)

SUPPORTED_EXTS = {".pdf", ".md", ".markdown"}

# Progress band for enrichment — 60% of wall clock, so it gets its own range.
ENRICH_START, ENRICH_END = 0.40, 0.75

STAGES = ("queued", "extracting", "structuring", "segmenting",
          "enriching", "embedding", "storing", "done", "error")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------- #
# status
# --------------------------------------------------------------------------- #

def _status_path(document_id: str) -> Path:
    return settings.status_dir / f"{document_id}.json"


def _set(document_id: str, stage: str, progress: float,
         unit_count: int = 0, error: str | None = None) -> None:
    """Atomic status write. Preserves unit_count once known so the UI never flickers to 0."""
    prior: dict = {}
    p = _status_path(document_id)
    if p.exists():
        try:
            prior = json.loads(p.read_text(encoding="utf-8"))
        except Exception:       # noqa: BLE001 — a corrupt status file is not worth failing over
            prior = {}
    _write_json_atomic(p, {
        "document_id": document_id,
        "stage": stage,
        "progress": round(float(progress), 3),
        "unit_count": int(unit_count or prior.get("unit_count") or 0),
        "error": error,
    })
    log.info("[stage] document_id=%s stage=%s progress=%.2f%s",
             document_id, stage, progress, f" error={error}" if error else "")


def set_stage(document_id: str, stage: str, progress: float,
              unit_count: int = 0, error: str | None = None) -> None:
    """Public helper — the route sets `queued` synchronously before returning, so
    M4's first poll never 404s on a healthy ingest."""
    _set(document_id, stage, progress, unit_count, error)


def get_status(document_id: str) -> dict:
    p = _status_path(document_id)
    if not p.exists():
        # A manifest with no status file means it was ingested in an earlier run.
        if manifest_store.exists(document_id):
            m = manifest_store.read(document_id)
            return {"document_id": document_id, "stage": "done", "progress": 1.0,
                    "unit_count": int(m.stats.get("unit_count") or 0), "error": None}
        raise FileNotFoundError(f"no status for document_id={document_id}")
    return json.loads(p.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# upload
# --------------------------------------------------------------------------- #

def _upload_meta_path(document_id: str) -> Path:
    return settings.uploads_dir / f"{document_id}.meta.json"


def _upload_path(document_id: str, ext: str) -> Path:
    return settings.uploads_dir / f"{document_id}{ext}"


def read_upload_meta(document_id: str) -> dict:
    p = _upload_meta_path(document_id)
    if not p.exists():
        raise FileNotFoundError(f"upload metadata missing for document_id={document_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def upload_exists(document_id: str) -> bool:
    """Public helper — backend/routes/documents.py needs it for its 404 check."""
    return _upload_meta_path(document_id).exists()


def title_from_filename(filename: str) -> str:
    return Path(filename).stem.replace("_", " ").replace("-", " ").title()


def upload(file_bytes: bytes, filename: str) -> dict:
    """-> {document_id, filename, checksum, already_ingested}.

    ALSO writes `data/uploads/{document_id}.meta.json`, which is load-bearing
    (contract §7): it is the only route by which filename / title / checksum reach
    the manifest, and both `list_documents()` and M1's stale badge depend on them.

    Re-uploading the same bytes is a no-op (design doc §17.3) — same checksum, same
    document_id, nothing rewritten.
    """
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"unsupported file type {ext or '(none)'}; supported: "
                         f"{', '.join(sorted(SUPPORTED_EXTS))}")

    checksum = sha256_file(file_bytes)
    document_id = doc_id(checksum)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)

    raw = _upload_path(document_id, ext)
    if not raw.exists():
        raw.write_bytes(file_bytes)
    if not _upload_meta_path(document_id).exists():
        _write_json_atomic(_upload_meta_path(document_id), {
            "document_id": document_id,
            "filename": filename,
            "checksum": checksum,
            "ext": ext,
            "title": title_from_filename(filename),
            "created_at": _now(),
        })
    already = manifest_store.exists(document_id)
    log.info("[upload] document_id=%s filename=%s already_ingested=%s",
             document_id, filename, already)
    return {"document_id": document_id, "filename": filename,
            "checksum": checksum, "already_ingested": already}


def upload_text(text: str, filename: str, document_id: str, title: str | None = None) -> dict:
    """Additive (12_MEM_B.MD §5.3) — owner: B, the one shared-file edit B is allowed.

    Unlike `upload()`, the caller supplies `document_id` directly (see
    `sources/ids.py` — a content-INDEPENDENT id) instead of it being derived from
    the checksum. That is what lets an edited Confluence page reuse its document_id
    across versions instead of minting a new document on every edit.

    Writes `data/uploads/{document_id}.md` plus the same `.meta.json` contract
    `upload()` writes. `already_ingested=True` when the checksum already on disk
    for this document_id is unchanged AND it has been ingested before, so
    `sync_service.sync()` can skip `ingest()` entirely on a no-op refresh.
    """
    ext = ".md"
    checksum = sha256_file(text.encode("utf-8"))
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)

    prior_meta: dict = {}
    if _upload_meta_path(document_id).exists():
        try:
            prior_meta = read_upload_meta(document_id)
        except Exception:      # noqa: BLE001 — a corrupt meta file must not block a resync
            prior_meta = {}
    unchanged = prior_meta.get("checksum") == checksum
    already_ingested = unchanged and manifest_store.exists(document_id)

    # `or not …exists()` matters: if the .md was cleaned up while its .meta.json
    # survived, "unchanged" would skip the write and the next ingest() would fail
    # with "uploaded file missing" on a page that looks perfectly healthy.
    if not unchanged or not _upload_path(document_id, ext).exists():
        _upload_path(document_id, ext).write_text(text, encoding="utf-8")
    _write_json_atomic(_upload_meta_path(document_id), {
        "document_id": document_id,
        "filename": filename,
        "checksum": checksum,
        "ext": ext,
        "title": title or prior_meta.get("title") or title_from_filename(filename),
        "created_at": prior_meta.get("created_at") or _now(),
    })
    log.info("[upload_text] document_id=%s filename=%s already_ingested=%s",
             document_id, filename, already_ingested)
    return {"document_id": document_id, "filename": filename,
            "checksum": checksum, "already_ingested": already_ingested}


# --------------------------------------------------------------------------- #
# ingest
# --------------------------------------------------------------------------- #

def ingest(document_id: str, domain: str = "general",
           relationships: list[dict] | None = None) -> None:
    """Run the five-stage pipeline. Long-running; called via BackgroundTasks.

    Never raises — every failure lands in the status file as stage=error so the UI
    can show it.
    """
    t0 = time.perf_counter()
    timings: dict[str, int] = {}

    def mark(name: str, start: float) -> None:
        timings[name] = int((time.perf_counter() - start) * 1000)

    try:
        meta = read_upload_meta(document_id)
    except FileNotFoundError:
        _set(document_id, "error", 0.0, error="upload metadata missing; re-upload")
        return

    try:
        _set(document_id, "queued", 0.0)
        upload_path = _upload_path(document_id, meta["ext"])
        if not upload_path.exists():
            raise FileNotFoundError(f"uploaded file missing at {upload_path}")

        prior = manifest_store.read(document_id) if manifest_store.exists(document_id) else None
        prior_hashes = {u.id: u.content_hash for u in iter_units(prior)} if prior else {}

        # ---- stages 1-3 (M1's parser drives the status via on_stage) ----
        t_parse = time.perf_counter()
        manifest = parse_document(
            str(upload_path), document_id, meta["title"], meta["checksum"], domain,
            on_stage=lambda stage, pct: _set(document_id, stage, pct),
        )
        mark("parse", t_parse)

        if not manifest.checksum:
            # M1's stale badge silently breaks without this.
            raise ValueError("parser returned a manifest with an empty checksum")
        manifest.filename = manifest.filename or meta["filename"]

        units = iter_units(manifest)
        _set(document_id, "enriching", ENRICH_START, unit_count=len(units))

        # ---- stage 4b: enrichment ----
        t_enrich = time.perf_counter()
        enrich_units(units, on_progress=lambda frac: _set(
            document_id, "enriching",
            ENRICH_START + (ENRICH_END - ENRICH_START) * frac, unit_count=len(units)))
        mark("enrich", t_enrich)

        # ---- stage 4a: embedding (AFTER enrichment — embed_text uses the summary) ----
        _set(document_id, "embedding", 0.80, unit_count=len(units))
        provider = get_provider()
        store = get_store()
        doc_meta = {"title": manifest.title, "domain": domain,
                    "source_format": manifest.source_format}

        existing = set(store.list_unit_ids(document_id))
        meta_changed = bool(prior) and (
            prior.title != manifest.title
            or prior.domain != domain
            or prior.source_format != manifest.source_format
        )
        changed = [u for u in units
                   if u.id not in existing
                   or prior_hashes.get(u.id) != u.content_hash
                   or meta_changed]

        t_embed = time.perf_counter()
        vectors = dict(zip(
            (u.id for u in changed),
            provider.embed([embed_text(u) for u in changed]),
        ))
        mark("embed", t_embed)

        # ---- stage 5: store (design doc §17.1 diff) ----
        _set(document_id, "storing", 0.92, unit_count=len(units))
        t_store = time.perf_counter()
        reconcile(document_id, units, vectors, doc_meta, prior_hashes,
                  existing=existing, changed=changed)
        mark("store", t_store)

        # ---- manifest ----
        manifest.domain = domain
        manifest.relationships = [Relationship(**r) for r in (relationships or [])]
        timings["total"] = int((time.perf_counter() - t0) * 1000)
        manifest.stats = {
            "section_count": _count_sections(manifest),
            "unit_count": len(units),
            "type_counts": dict(Counter(u.content_type.value for u in units)),
            "timings_ms": timings,
        }
        manifest.provider = {
            "embedding_provider": provider.name,
            "embedding_dim": provider.dim,
            "enrich_model": settings.enrich_model if settings.enrich_enabled else "heuristic",
        }
        manifest.manifest_version = (prior.manifest_version + 1) if prior else 1
        manifest_store.write(manifest)

        _set(document_id, "done", 1.0, unit_count=len(units))
        log.info("[ingest] document_id=%s done units=%d in %dms",
                 document_id, len(units), timings["total"])
    except Exception as e:      # noqa: BLE001 — a BackgroundTask exception vanishes silently
        log.exception("[ingest] document_id=%s failed", document_id)
        _set(document_id, "error", 0.0, error=f"{type(e).__name__}: {e}")


def _count_sections(manifest: DocumentManifest) -> int:
    total = 0

    def walk(s) -> None:
        nonlocal total
        total += 1
        for c in s.children:
            walk(c)

    for s in manifest.sections:
        walk(s)
    return total


def reconcile(document_id: str, units: list[SemanticUnit], vectors: dict,
              doc_meta: dict, prior_hashes: dict,
              existing: set[str] | None = None,
              changed: list[SemanticUnit] | None = None) -> None:
    """Design doc §17.1 diff: insert / update / delete by structural unit_id.

    Unchanged slots are left alone — no empty-index window (unlike
    delete-all-then-insert), maximal enrichment-cache reuse, and queries stay
    consistent throughout an update.

    `existing` and `changed` are optional so `ingest()` can pass the sets it
    already computed to embed only what changed; omit them and this recomputes.
    """
    store = get_store()
    if existing is None:
        existing = set(store.list_unit_ids(document_id))
    if changed is None:
        changed = [u for u in units if prior_hashes.get(u.id) != u.content_hash]

    incoming = {u.id for u in units}
    gone = sorted(existing - incoming)

    if gone:
        store.delete(gone)
    if changed:
        missing_vecs = [u.id for u in changed if u.id not in vectors]
        if missing_vecs:
            raise ValueError(f"reconcile: no embedding for {len(missing_vecs)} changed units")
        store.upsert(changed, [vectors[u.id] for u in changed], doc_meta)

    inserted = len([u for u in changed if u.id not in existing])
    updated = len(changed) - inserted
    log.info("reconcile: +%d ~%d -%d =%d",
             inserted, updated, len(gone), len(units) - len(changed))


# --------------------------------------------------------------------------- #
# read / delete
# --------------------------------------------------------------------------- #

def list_documents() -> list[dict]:
    """Contract §8.1 shape exactly. `relationships` is included because M4's Tab 4
    uses it to preselect the validation pair."""
    out = []
    for m in manifest_store.list_all():
        out.append({
            "document_id": m.id,
            "title": m.title,
            "filename": m.filename,
            "domain": m.domain,
            "source_format": m.source_format,
            "unit_count": int(m.stats.get("unit_count") or 0),
            "section_count": int(m.stats.get("section_count") or 0),
            "type_counts": dict(m.stats.get("type_counts") or {}),
            "created_at": m.created_at,
            "relationships": [r.model_dump() for r in m.relationships],
        })
    return out


def get_sections(document_id: str) -> DocumentManifest:
    """The manifest as-is — M4's section-tree viewer (cut-line #6)."""
    return manifest_store.read(document_id)


def delete_document(document_id: str) -> dict:
    """Remove the doc, its vectors, its upload and its status.

    Contract §7 types this `-> None`, but §8.1's response needs `units_removed`,
    so it returns the count; the route passes it straight through.
    """
    store = get_store()
    unit_ids = store.list_unit_ids(document_id)
    if unit_ids:
        store.delete(unit_ids)
    manifest_store.delete(document_id)

    ext = ""
    try:
        ext = read_upload_meta(document_id).get("ext", "")
    except FileNotFoundError:
        pass
    for p in (_upload_path(document_id, ext) if ext else None,
              _upload_meta_path(document_id),
              _status_path(document_id)):
        if p is not None:
            Path(p).unlink(missing_ok=True)

    log.info("[delete] document_id=%s units_removed=%d", document_id, len(unit_ids))
    return {"document_id": document_id, "deleted": True, "units_removed": len(unit_ids)}
