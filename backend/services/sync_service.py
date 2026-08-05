"""Confluence source management + incremental refresh (12_MEM_B.MD §P2) — owner: B.

State lives at `data/sources/{source_id}.json` (gitignored like the rest of
`data/`, same convention `manifest_store.py` / `ingestion_service.py` use).

`sync()` is the whole feature:
  1. `provider.list_pages(space)` — cheap, metadata + version only.
  2. Per page: stored version == remote version AND a manifest already exists ->
     skip, no `fetch_page` call. That IS the incrementality.
  3. Otherwise `fetch_page` -> markdown -> `ingestion_service.upload_text()`. A
     same-bytes `already_ingested=True` result is also a skip.
  4. `ingest()` synchronously, inside the sync worker (it already runs off the
     event loop via `anyio.to_thread` when the scheduler calls it). The existing
     pipeline does the rest: the enrichment cache means unchanged units cost zero
     Claude calls.
  5. Diff the manifest before/after by `content_hash` to report
     `units_upserted` / `units_deleted` / `changed_unit_ids` — the same comparison
     `ingestion_service.reconcile()` makes internally, computed here with only its
     public read API so this file never has to touch `ingest()`/`reconcile()`.
  6. Pages absent from `list_pages` this time -> `delete_document()`, reported.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from backend.config import settings
from backend.models.core import iter_units
from backend.services import ingestion_service, manifest_store
from sources.base import SourceProvider
from sources.env import env as _env
from sources.html_to_md import html_to_md
from sources.ids import source_document_id

log = logging.getLogger(__name__)

HISTORY_CAP = 10
SCHEDULER_TICK_S = 30
SCHEDULER_FLOOR_S = 60          # 12_MEM_B.MD §P2: "floor 60s, per-source interval"


def _sources_dir() -> Path:
    p = Path(settings.data_dir) / "sources"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _path(source_id: str) -> Path:
    return _sources_dir() / f"{source_id}.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_dt(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _read(source_id: str) -> dict:
    p = _path(source_id)
    if not p.exists():
        raise FileNotFoundError(f"no source for source_id={source_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def _write(rec: dict) -> None:
    _write_json_atomic(_path(rec["source_id"]), rec)


def slug(s: str) -> str:
    s = (s or "").strip().lower()
    out, prev_dash = [], False
    for ch in s:
        if ch.isalnum():
            out.append(ch)
            prev_dash = False
        elif not prev_dash:
            out.append("-")
            prev_dash = True
    return "".join(out).strip("-")[:64] or "page"


# One lock per source_id, process-wide — guards against a manual sync and a
# scheduled one overlapping (12_MEM_B.MD risk table).
_LOCKS: dict[str, Lock] = {}
_LOCKS_GUARD = Lock()


def _lock_for(source_id: str) -> Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(source_id, Lock())


# Provider instances are cached per source_id (process-wide) so the fixture
# provider's generation counter (sources/providers/fixture.py) survives across
# repeated "Refresh now" clicks within one process, the way a real Confluence
# space's version numbers would.
_PROVIDERS: dict[str, SourceProvider] = {}
_PROVIDERS_GUARD = Lock()


def _provider_for(source_id: str, kind: str) -> SourceProvider:
    with _PROVIDERS_GUARD:
        if source_id not in _PROVIDERS:
            # Cut-line #1 (12_MEM_B.MD §7): one env var away from a live connector.
            if _env("SKE_SOURCE_PROVIDER").lower() == "fixture":
                from sources.providers.fixture import FixtureProvider

                _PROVIDERS[source_id] = FixtureProvider()
            elif kind == "confluence":
                from sources.providers.confluence_mcp import ConfluenceMCPProvider

                _PROVIDERS[source_id] = ConfluenceMCPProvider()
            else:
                raise ValueError(f"no provider for source kind {kind!r}")
        return _PROVIDERS[source_id]


# --------------------------------------------------------------------------- #
# CRUD (contract §5.4)
# --------------------------------------------------------------------------- #

def _public(rec: dict) -> dict:
    """Drop the internal `pages` map — it's plumbing, not part of the §5.4 shape."""
    return {k: v for k, v in rec.items() if k != "pages"}


def create_source(kind: str, space: str, label: str | None = None,
                   domain: str | None = None, refresh_seconds: int = 0) -> dict:
    if kind == "github":
        # Route layer turns this into a 501 with the message verbatim (§5.4 /
        # 12_MEM_B.MD: "no fake success anywhere").
        raise NotImplementedError("GitHub source is not implemented in this build")
    if kind != "confluence":
        raise ValueError(f"unknown source kind {kind!r}; supported: confluence")
    if not (space or "").strip():
        raise ValueError("space is required")

    source_id = f"{kind}-{slug(space)}-{uuid.uuid4().hex[:8]}"
    rec = {
        "source_id": source_id,
        "kind": kind,
        "space": space,
        "label": label or f"{kind}:{space}",
        "domain": domain or slug(space),
        "enabled": True,
        "refresh_seconds": max(0, int(refresh_seconds or 0)),
        "status": "idle",
        "created_at": _now(),
        "last_synced_at": None,
        "page_count": 0,
        "document_ids": [],
        "pages": {},                # page_id -> {document_id, version, checksum, title, url}
        "last_result": None,
        "history": [],
        "error": None,
    }
    _write(rec)
    log.info("[sources] created source_id=%s kind=%s space=%s", source_id, kind, space)
    return _public(rec)


def list_sources() -> list[dict]:
    out = []
    for p in sorted(_sources_dir().glob("*.json")):
        try:
            out.append(_public(json.loads(p.read_text(encoding="utf-8"))))
        except Exception as e:      # noqa: BLE001 — one bad file must not blank the list
            log.warning("[sources] skipping unreadable %s: %s", p.name, e)
    return sorted(out, key=lambda r: r["created_at"], reverse=True)


def get_source(source_id: str) -> dict:
    rec = _read(source_id)
    out = _public(rec)
    out["history"] = rec.get("history", [])
    return out


def patch_source(source_id: str, refresh_seconds: int | None = None,
                  enabled: bool | None = None) -> dict:
    rec = _read(source_id)
    if refresh_seconds is not None:
        rec["refresh_seconds"] = max(0, int(refresh_seconds))
    if enabled is not None:
        rec["enabled"] = bool(enabled)
    _write(rec)
    return _public(rec)


def delete_source(source_id: str) -> dict:
    rec = _read(source_id)
    document_ids = sorted({p["document_id"] for p in rec.get("pages", {}).values()})
    for doc_id in document_ids:
        try:
            ingestion_service.delete_document(doc_id)
        except Exception as e:      # noqa: BLE001 — a partially-cleaned source is still deleted
            log.warning("[sources] delete_document(%s) failed: %s: %s",
                        doc_id, type(e).__name__, e)
    _path(source_id).unlink(missing_ok=True)
    with _PROVIDERS_GUARD:
        _PROVIDERS.pop(source_id, None)
    log.info("[sources] deleted source_id=%s documents_removed=%d", source_id, len(document_ids))
    return {"source_id": source_id, "deleted": True, "documents_removed": document_ids}


# --------------------------------------------------------------------------- #
# sync — THE function
# --------------------------------------------------------------------------- #

def _arm_generation(provider: SourceProvider, rec: dict) -> None:
    """Tell a replay provider which snapshot to serve, derived from what is ALREADY
    on disk for this source — never from an in-process call counter.

    Why it matters (rehearsal safety): a counter is consumed by the first
    run-through and reset by any backend restart, which on the second rehearsal
    either shows no delta at all or shows the versions running *backwards*
    (v5 -> v4) with the narrative inverted. Deriving it from state means:
    never synced -> "before" snapshot; synced at least once -> "after" snapshot,
    stable across restarts and repeatable by deleting and re-adding the source.
    `SKE_FIXTURE_GEN=0|1` forces it when rehearsing.
    """
    setter = getattr(provider, "set_generation", None)
    if not callable(setter):
        return
    forced = _env("SKE_FIXTURE_GEN")
    if forced in ("0", "1"):
        setter(int(forced))
        return
    # "Has this source ever completed a clean sync?" — NOT "are any pages recorded?".
    # A first sync that half-failed records a few pages; keying off that would flip the
    # space to the "after" snapshot with most pages still un-ingested, and the
    # "7 seen, 1 changed, 6 skipped" beat would be unreachable without a delete.
    done_clean = bool(rec.get("last_synced_at")) and not (rec.get("last_result") or {}).get("pages_failed")
    setter(1 if done_clean else 0)


def _diff_and_ingest(document_id: str, domain: str) -> tuple[int, int, list[str]]:
    """Ingest, then diff manifests by content_hash to get units_upserted/deleted —
    the same comparison `reconcile()` makes internally, computed here with only its
    public read API. Raises if the ingest itself failed."""
    prior = manifest_store.read(document_id) if manifest_store.exists(document_id) else None
    prior_hashes = {u.id: u.content_hash for u in iter_units(prior)} if prior else {}

    ingestion_service.ingest(document_id, domain=domain)      # never raises; check status

    status = ingestion_service.get_status(document_id)
    if status.get("stage") == "error":
        raise RuntimeError(status.get("error") or "ingest failed")

    new_units = iter_units(manifest_store.read(document_id))
    changed = [u for u in new_units if prior_hashes.get(u.id) != u.content_hash]
    deleted = set(prior_hashes) - {u.id for u in new_units}
    return len(changed), len(deleted), [u.id for u in changed]


def sync(source_id: str) -> dict:
    """Never raises to the caller for a connector failure — an unreachable or
    unauthenticated Confluence lands as status:"error" with a readable message
    (12_MEM_B.MD P3.3), not an exception. Returns `last_result`."""
    lock = _lock_for(source_id)
    if not lock.acquire(blocking=False):
        rec = _read(source_id)
        return rec.get("last_result") or {"status": "syncing",
                                          "note": "a sync for this source is already running"}
    try:
        rec = _read(source_id)
        rec["status"] = "syncing"
        rec["error"] = None
        _write(rec)
        t0 = time.perf_counter()

        try:
            provider = _provider_for(source_id, rec["kind"])
            _arm_generation(provider, rec)
            remote_pages = provider.list_pages(rec["space"])
        except Exception as e:      # noqa: BLE001 — connector failure -> status:"error"
            rec["status"] = "error"
            rec["error"] = f"{type(e).__name__}: {e}"
            _write(rec)
            log.warning("[sources] sync source_id=%s list_pages failed: %s",
                        source_id, rec["error"])
            return {"pages_seen": 0, "pages_changed": 0, "pages_skipped": 0,
                    "pages_deleted": 0, "units_upserted": 0, "units_deleted": 0,
                    "took_ms": 0, "changed_pages": [], "error": rec["error"]}

        pages_seen = pages_changed = pages_skipped = pages_deleted = pages_failed = 0
        units_upserted = units_deleted = 0
        changed_pages: list[dict] = []
        seen_page_ids: set[str] = set()
        first_error: str | None = None

        for page in remote_pages:
            pages_seen += 1
            seen_page_ids.add(page.page_id)
            document_id = source_document_id(rec["kind"], rec["space"], page.page_id)
            stored = rec["pages"].get(page.page_id)

            # The cheap skip: version unchanged AND we actually have a manifest for it.
            if (stored and stored.get("version") == page.version
                    and manifest_store.exists(document_id)):
                pages_skipped += 1
                continue

            try:
                full = provider.fetch_page(page.page_id)
                md = html_to_md(full.body_html) if full.body_html else full.body_md
                upload = ingestion_service.upload_text(
                    md, f"{slug(full.title)}.md", document_id, title=full.title)

                if upload["already_ingested"]:
                    # Same bytes, version bumped for an unrelated reason (e.g. a
                    # comment or permission change) — skip re-ingesting, still
                    # record the new version so we don't re-check it every tick.
                    pages_skipped += 1
                    rec["pages"][page.page_id] = {
                        "document_id": document_id, "version": full.version,
                        "checksum": upload["checksum"], "title": full.title, "url": full.url,
                    }
                    log.info("[sources] source_id=%s page_id=%s already_ingested, version bump only",
                             source_id, page.page_id)
                    continue

                from_version = stored.get("version") if stored else None
                upserted, deleted, changed_unit_ids = _diff_and_ingest(document_id, rec["domain"])
                units_upserted += upserted
                units_deleted += deleted
                pages_changed += 1
                changed_pages.append({
                    "page_id": page.page_id, "title": full.title,
                    "from_version": from_version, "to_version": full.version,
                    "document_id": document_id, "changed_unit_ids": changed_unit_ids,
                })
                rec["pages"][page.page_id] = {
                    "document_id": document_id, "version": full.version,
                    "checksum": upload["checksum"], "title": full.title, "url": full.url,
                }
            except Exception as e:      # noqa: BLE001 — one bad page must not void the sync
                pages_failed += 1
                if first_error is None:
                    first_error = f"{page.title}: {type(e).__name__}: {e}"
                log.warning("[sources] sync source_id=%s page_id=%s failed: %s: %s",
                            source_id, page.page_id, type(e).__name__, e)

        # Vanished pages: stored on disk but absent from this list_pages call.
        for page_id in sorted(set(rec["pages"]) - seen_page_ids):
            stored = rec["pages"].pop(page_id, None)
            if not stored:
                continue
            try:
                removal = ingestion_service.delete_document(stored["document_id"])
                units_deleted += int(removal.get("units_removed") or 0)
            except Exception as e:      # noqa: BLE001
                log.warning("[sources] delete vanished page %s failed: %s: %s",
                            page_id, type(e).__name__, e)
            pages_deleted += 1

        # A sync in which every page failed must NOT read as a clean, successful
        # sync (12_MEM_B.MD P3.3: "an unreachable connector must leave
        # status:'error' with a readable message, not a spinner"). Page-level
        # failures were previously swallowed, so "7 seen, 0 changed, 0 skipped"
        # looked like "nothing changed" instead of "everything broke".
        failed_everything = pages_failed > 0 and pages_failed == pages_seen
        result = {
            "pages_seen": pages_seen, "pages_changed": pages_changed,
            "pages_skipped": pages_skipped, "pages_deleted": pages_deleted,
            "pages_failed": pages_failed,
            "units_upserted": units_upserted, "units_deleted": units_deleted,
            "took_ms": int((time.perf_counter() - t0) * 1000),
            "changed_pages": changed_pages,
            "error": first_error if pages_failed else None,
        }

        # status goes to "error" only when the whole sync was a wash; a partial failure
        # stays "idle" (most pages did sync) but still carries the message, so the card
        # never shows a clean green state next to an amber "3 pages failed" banner.
        rec["status"] = "error" if failed_everything else "idle"
        rec["error"] = first_error if pages_failed else None
        rec["last_synced_at"] = _now()
        rec["page_count"] = len(rec["pages"])
        rec["document_ids"] = sorted({p["document_id"] for p in rec["pages"].values()})
        rec["last_result"] = result
        rec["history"] = ([result] + rec.get("history", []))[:HISTORY_CAP]
        _write(rec)

        log.info("[sources] sync source_id=%s pages_seen=%d changed=%d skipped=%d deleted=%d "
                 "units_upserted=%d units_deleted=%d took_ms=%d", source_id, pages_seen,
                 pages_changed, pages_skipped, pages_deleted, units_upserted, units_deleted,
                 result["took_ms"])
        return result
    finally:
        lock.release()


# --------------------------------------------------------------------------- #
# scheduler
# --------------------------------------------------------------------------- #

async def start_scheduler() -> None:
    """One asyncio task, ticking every 30s. Dispatches `sync()` — blocking, calls
    the models — through a worker thread so the event loop never stalls. The
    per-source lock inside `sync()` means a manual sync and a scheduled one never
    overlap. An exception anywhere in here must never kill the loop."""
    import anyio

    log.info("[sources] scheduler started (tick=%ds floor=%ds)",
              SCHEDULER_TICK_S, SCHEDULER_FLOOR_S)
    while True:
        try:
            due: list[str] = []
            for rec in list_sources():
                if not rec.get("enabled") or rec.get("status") == "syncing":
                    continue
                refresh_seconds = int(rec.get("refresh_seconds") or 0)
                if refresh_seconds <= 0:
                    continue          # 0 == manual only
                interval = max(SCHEDULER_FLOOR_S, refresh_seconds)
                last = rec.get("last_synced_at")
                if last is None:
                    due.append(rec["source_id"])
                    continue
                elapsed = (datetime.now(timezone.utc) - _parse_dt(last)).total_seconds()
                if elapsed >= interval:
                    due.append(rec["source_id"])

            for source_id in due:
                try:
                    await anyio.to_thread.run_sync(sync, source_id)
                except Exception as e:      # noqa: BLE001 — one source's failure ≠ the loop dying
                    log.warning("[sources] scheduled sync %s failed: %s: %s",
                                source_id, type(e).__name__, e)
        except Exception as e:      # noqa: BLE001 — the loop itself must never die
            log.warning("[sources] scheduler tick failed: %s: %s", type(e).__name__, e)

        await asyncio.sleep(SCHEDULER_TICK_S)
