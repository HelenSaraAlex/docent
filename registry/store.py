"""Read/write registry/skills/<domain>/{SKILL.md, metadata.json} — owner: M1 (Day 2).

Folder convention encodes skill type (design doc §9.3):
  skills/<domain>/            knowledge skills (auto-generated from a document)
  skills/workflows/<name>/    capability skills (procedures over the MCP tools)

Pure filesystem IO: no LLM calls, no staleness logic (that is read-time and lives in
`registry_service`, contract §8.4). The registry is git-tracked on purpose — a published
skill is an artifact of the build, not runtime data under `data/`.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

SKILLS_ROOT = Path(__file__).with_name("skills")
WORKFLOWS_DIRNAME = "workflows"
SKILL_FILE = "SKILL.md"
META_FILE = "metadata.json"

_SLUG_STRIP = re.compile(r"[^a-z0-9-]+")
_SLUG_DASHES = re.compile(r"-{2,}")


def slugify(name: str) -> str:
    """`SWIFT MT103 (2026)` -> `swift-mt103-2026`. Raises on anything path-traversal-ish."""
    raw = (name or "").strip()
    if not raw:
        raise ValueError("domain must not be empty")
    if ".." in raw or "/" in raw or "\\" in raw:
        raise ValueError(f"illegal domain name: {name!r}")
    slug = _SLUG_DASHES.sub("-", _SLUG_STRIP.sub("-", raw.lower())).strip("-")
    if not slug:
        raise ValueError(f"domain has no usable characters: {name!r}")
    return slug


def skill_dir(domain: str, kind: str = "knowledge") -> Path:
    slug = slugify(domain)
    return (SKILLS_ROOT / WORKFLOWS_DIRNAME / slug) if kind == "capability" \
        else (SKILLS_ROOT / slug)


def _sync_frontmatter_version(skill_md: str, version: int) -> str:
    """Keep `version:` in SKILL.md's frontmatter equal to metadata.json's.

    An edit through PUT rewrites the markdown verbatim while `write_skill` bumps the
    metadata version, so the drawer used to render a `v2` chip directly above
    `version: 1` in the frontmatter. Only the first frontmatter block is touched, and
    a skill with no frontmatter is returned untouched.
    """
    if not skill_md.startswith("---"):
        return skill_md
    end = skill_md.find("\n---", 3)
    if end == -1:
        return skill_md
    head, rest = skill_md[:end], skill_md[end:]
    # `[ \t]` and the lookahead, not `\s*$`: `\s` would swallow the `\r` of a CRLF
    # file (this repo is checked out CRLF on Windows) and the newline that follows,
    # deleting the blank line after the frontmatter.
    pattern = r"(?m)^(version:)[ \t]*\d+[ \t]*(?=\r?$)"
    if re.search(pattern, head):
        head = re.sub(pattern, rf"\g<1> {version}", head)
    return head + rest


def write_skill(domain: str, skill_md: str, metadata: dict) -> str:
    """Write SKILL.md + metadata.json; bump `version` if the folder already exists. -> path."""
    kind = "capability" if metadata.get("type") == "capability" else "knowledge"
    dest = skill_dir(domain, kind)
    previous = _read_json(dest / META_FILE)
    if previous:
        metadata["version"] = int(previous.get("version", 1)) + 1
    metadata.setdefault("version", 1)
    dest.mkdir(parents=True, exist_ok=True)
    skill_md = _sync_frontmatter_version(skill_md, metadata["version"])
    (dest / SKILL_FILE).write_text(skill_md if skill_md.endswith("\n") else skill_md + "\n",
                                  encoding="utf-8")
    (dest / META_FILE).write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
                                 encoding="utf-8")
    rel = dest.relative_to(SKILLS_ROOT.parent.parent) if SKILLS_ROOT.parent.parent in dest.parents \
        else dest
    log.info("[registry] published %s v%s -> %s", metadata.get("name", domain),
             metadata["version"], rel)
    return str(rel).replace("\\", "/")


def update_skill(domain: str, skill_md: str | None, metadata_patch: dict) -> tuple[str, dict]:
    """Merge a patch into metadata.json, optionally replace SKILL.md, bump version.

    -> (path, metadata). Create and edit deliberately share one code path — and one
    versioning rule — by both ending in write_skill(). Raises FileNotFoundError if the
    skill is not published.
    """
    current = read_skill(domain)                    # FileNotFoundError if absent
    meta = dict(current["metadata"])
    meta.update({k: v for k, v in (metadata_patch or {}).items() if v is not None})
    md = skill_md if (skill_md or "").strip() else current["skill_md"]
    path = write_skill(domain, md, meta)             # bumps version, rewrites both files
    return path, meta


def read_skill(domain: str) -> dict:
    """-> {skill_md, metadata}. Raises FileNotFoundError if the skill is not published."""
    for kind in ("knowledge", "capability"):
        d = skill_dir(domain, kind)
        if (d / SKILL_FILE).exists():
            return {"skill_md": (d / SKILL_FILE).read_text(encoding="utf-8"),
                    "metadata": _read_json(d / META_FILE) or _synthetic_metadata(d, kind)}
    raise FileNotFoundError(f"no published skill for domain={domain!r}")


def list_metadata() -> list[dict]:
    """Every published skill's metadata.json, knowledge skills first, then capabilities."""
    out: list[dict] = []
    if not SKILLS_ROOT.exists():
        return out
    for d in sorted(SKILLS_ROOT.iterdir()):
        if d.is_dir() and d.name != WORKFLOWS_DIRNAME:
            meta = _load_dir(d, "knowledge")
            if meta:
                out.append(meta)
    wf = SKILLS_ROOT / WORKFLOWS_DIRNAME
    if wf.exists():
        for d in sorted(wf.iterdir()):
            if d.is_dir():
                meta = _load_dir(d, "capability")
                if meta:
                    out.append(meta)
    return out


def exists(domain: str) -> bool:
    return any((skill_dir(domain, k) / SKILL_FILE).exists() for k in ("knowledge", "capability"))


def delete_skill(domain: str) -> str | None:
    """Remove SKILL.md + metadata.json. -> the deleted skill's type, or None if absent.

    `slugify` inside `skill_dir` is what makes this safe: a domain containing `..` or a
    separator is rejected before any path is touched. A leftover file (an editor swap
    file, .DS_Store) leaves the directory in place rather than failing the delete —
    a 500 here during a demo would look like data loss.
    """
    for kind in ("knowledge", "capability"):
        d = skill_dir(domain, kind)
        if (d / SKILL_FILE).exists():
            recorded = (_read_json(d / META_FILE) or {}).get("type") or kind
            for f in (d / SKILL_FILE, d / META_FILE):
                f.unlink(missing_ok=True)
            try:
                d.rmdir()
            except OSError:         # not empty — leave whatever else is in there
                log.info("[registry] %s deleted but directory not empty", domain)
            log.info("[registry] deleted %s (%s)", domain, recorded)
            return str(recorded)
    return None


# Aliases matching the names used in the M1 plan prose (store.write / store.list_all).
write = write_skill
read = read_skill
update = update_skill
list_all = list_metadata


# --------------------------------------------------------------------------- #
def _load_dir(d: Path, kind: str) -> dict | None:
    if not (d / SKILL_FILE).exists():
        return None
    meta = _read_json(d / META_FILE) or _synthetic_metadata(d, kind)
    meta.setdefault("name", d.name)
    meta.setdefault("domain", d.name)
    meta.setdefault("type", kind)
    return meta


def _read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception as e:      # noqa: BLE001 — one corrupt file must not blank the registry
        log.warning("[registry] unreadable %s: %s", path, e)
        return None


def _synthetic_metadata(d: Path, kind: str) -> dict:
    """A hand-dropped SKILL.md with no metadata.json still shows up in the grid."""
    return {"name": d.name, "domain": d.name, "type": kind, "description": "",
            "tags": [], "version": 1, "created_at": ""}
