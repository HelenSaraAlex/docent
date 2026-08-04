"""Validate the three fixture manifests and install them into data/manifests/.

Owner: M1 — Hour-1 deliverable (contract §10). This is what stops M2/M3/M4 idling
while the real PDF parser is being hardened.

    python scripts/make_fixtures.py            # validate + install
    python scripts/make_fixtures.py --check    # validate only, write nothing

Fixture document_ids are LITERAL and preserved verbatim (contract §5) because they
are hard-coded in data/fixtures/api/*.json and in everyone's test commands:

  fixsample001  sample_manifest.json      ~30 units across >=5 content types
  aaa111        policy_manifest.json      Specification/Procedure units — the doc being CHECKED
  bbb222        validation_manifest.json  ValidationRule units — the CHECKLIST,
                                          relationships -> validates aaa111

Only `section_id` / `unit_id` / `content_hash` / `token_count` / `order_index` and
`stats` are (re)computed, from the literal document_id. `doc_id()` applies to real
uploads only.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import settings                                     # noqa: E402
from backend.models.core import DocumentManifest, Section, iter_units    # noqa: E402
from backend.models.ids import content_hash, section_id, unit_id         # noqa: E402
from backend.services import manifest_store                             # noqa: E402

FIXTURES: list[tuple[str, str]] = [
    ("sample_manifest.json", "fixsample001"),
    ("policy_manifest.json", "aaa111"),
    ("validation_manifest.json", "bbb222"),
]


def _tokens(text: str) -> int:
    """Rough token count. tiktoken when available, else ~4 chars/token."""
    try:
        import tiktoken

        return len(tiktoken.get_encoding("cl100k_base").encode(text))
    except Exception:       # noqa: BLE001 — offline or not installed: the estimate is fine
        return max(1, len(text) // 4)


def _renumber(m: DocumentManifest) -> DocumentManifest:
    """Recompute every derived id in reading order, from the literal document_id."""
    did = m.id
    order = 0

    def walk(s: Section, parent_path: str | None = None) -> None:
        nonlocal order
        # A path given in the fixture wins; otherwise derive a breadcrumb.
        if not s.path:
            s.path = f"{parent_path} > {s.heading}" if parent_path else s.heading
        s.id = section_id(did, s.path)
        for ordinal, u in enumerate(s.units):
            u.document_id = did
            u.section_id = s.id
            u.section_path = s.path
            u.heading = u.heading or s.heading
            u.id = unit_id(did, s.path, ordinal)
            u.content_hash = content_hash(u.content)
            u.token_count = _tokens(u.content)
            u.order_index = order
            order += 1
        for c in s.children:
            walk(c, s.path)

    for i, s in enumerate(m.sections):
        s.order_index = i
        walk(s)

    units = iter_units(m)
    sections = 0

    def count(s: Section) -> None:
        nonlocal sections
        sections += 1
        for c in s.children:
            count(c)

    for s in m.sections:
        count(s)

    m.stats = {
        "section_count": sections,
        "unit_count": len(units),
        "type_counts": dict(Counter(u.content_type.value for u in units)),
        "timings_ms": {},
    }
    return m


def main(argv: list[str] | None = None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    check_only = "--check" in argv

    src_dir = settings.fixtures_dir
    failures = 0
    for filename, expected_id in FIXTURES:
        path = src_dir / filename
        if not path.exists():
            print(f"FAIL {filename}: not found at {path}")
            failures += 1
            continue
        try:
            m = DocumentManifest.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception as e:      # noqa: BLE001
            print(f"FAIL {filename}: not a valid DocumentManifest — {type(e).__name__}: {e}")
            failures += 1
            continue
        if m.id != expected_id:
            print(f"FAIL {filename}: document_id is {m.id!r}, must be the literal {expected_id!r}")
            failures += 1
            continue
        if not m.checksum:
            print(f"FAIL {filename}: empty checksum (M1's stale badge depends on it)")
            failures += 1
            continue

        m = _renumber(m)
        units = iter_units(m)
        types = m.stats["type_counts"]
        rels = ", ".join(f"{r.type}->{r.target_document_id}" for r in m.relationships) or "none"

        if check_only:
            print(f"OK   {expected_id:14s} {m.title!r} — {len(units)} units, "
                  f"{m.stats['section_count']} sections, {len(types)} types, rel: {rels}")
            continue

        manifest_store.write(m)
        print(f"wrote {expected_id:14s} {m.title!r} -> {settings.manifests_dir / (m.id + '.json')}")
        print(f"      {len(units)} units · {m.stats['section_count']} sections · rel: {rels}")
        print(f"      types: {json.dumps(types, sort_keys=True)}")

    if failures:
        print(f"\n{failures} fixture(s) failed validation")
        return 1
    if not check_only:
        print("\nfixture document_ids: " + "  ".join(i for _, i in FIXTURES))
        print("next: python scripts/smoke_store.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
