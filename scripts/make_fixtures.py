"""Validate the three fixture manifests and install them into data/manifests/.

Owner: M1 — HOUR 1 deliverable (contract §10). This is what unblocks M2/M3/M4
before the real PDF parser exists.

    python scripts/make_fixtures.py

Fixture document_ids are LITERAL and preserved verbatim (contract §5):
  fixsample001  data/fixtures/sample_manifest.json      ~30 units, >=5 content types
  aaa111        data/fixtures/policy_manifest.json      ~15 Specification/Procedure units (checked doc)
  bbb222        data/fixtures/validation_manifest.json  ~12 ValidationRule units (rules doc),
                                                        relationships -> validates aaa111

Only section_id / unit_id / content_hash are recomputed, from the literal document_id.
"""
from __future__ import annotations
import sys

FIXTURES = [
    ("sample_manifest.json", "fixsample001"),
    ("policy_manifest.json", "aaa111"),
    ("validation_manifest.json", "bbb222"),
]


def main(argv: list[str] | None = None) -> int:
    raise NotImplementedError("M1: scripts/make_fixtures.py")


if __name__ == "__main__":
    sys.exit(main())
