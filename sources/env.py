"""Env reading that also honours `.env` — owner: B.

Why this exists: `backend/config.py` loads `.env` through pydantic-settings, which
populates the `Settings` object and **not** `os.environ`. Every phase-1 flag is
therefore configured in `.env`, but the phase-2 source vars are read with
`os.environ.get(...)` — so `SKE_SOURCE_PROVIDER=fixture` or `CONFLUENCE_API_TOKEN=…`
placed in `.env`, following the project's own documented convention, was a silent
no-op and the only working path was `export`ing in the shell first.

`env()` checks the real environment first (so `export` still wins, and so a Claude
Desktop `env` block still wins), then falls back to `.env` at the repo root. The file
is re-read when its mtime moves, so editing `.env` mid-session takes effect on the
next call instead of needing a restart. Never raises: a missing or malformed `.env`
returns the default.

Line handling matches what people actually paste: a leading `export `, surrounding
quotes, and an unquoted trailing `# comment` are all tolerated. Values may contain
`=` (base64 padding survives).
"""
from __future__ import annotations

import os
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ENV_PATH = _REPO_ROOT / ".env"
_CACHE: dict[str, str] | None = None
_CACHE_MTIME: float | None = None


def _strip_value(raw: str) -> str:
    val = raw.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]          # quoted: take it verbatim, comments and all
    # Unquoted: an inline comment ends the value. `#` with no leading space is
    # ambiguous, so only treat " #" as a comment marker.
    cut = val.find(" #")
    if cut != -1:
        val = val[:cut]
    return val.strip()


def _dotenv() -> dict[str, str]:
    global _CACHE, _CACHE_MTIME
    try:
        mtime = _ENV_PATH.stat().st_mtime
    except OSError:
        _CACHE, _CACHE_MTIME = {}, None
        return _CACHE
    if _CACHE is not None and _CACHE_MTIME == mtime:
        return _CACHE

    values: dict[str, str] = {}
    try:
        for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            values[key.strip()] = _strip_value(val)
    except Exception:      # noqa: BLE001 — a malformed .env must never break a sync
        values = {}
    _CACHE, _CACHE_MTIME = values, mtime
    return values


def env(name: str, default: str = "") -> str:
    val = os.environ.get(name)
    if val is not None and val.strip():
        return val.strip()
    if val is not None and not val.strip():
        # Explicitly set to empty in the shell means "unset this", not "fall back to
        # whatever .env says" — otherwise `set SKE_FIXTURE_GEN=` on Windows silently
        # keeps the .env value.
        return default
    return (_dotenv().get(name) or default).strip()


def reset_cache() -> None:
    """Forget the parsed `.env`. Called by tests; normal use relies on the mtime check."""
    global _CACHE, _CACHE_MTIME
    _CACHE, _CACHE_MTIME = None, None
