"""CP1 proof for the write path — owner: M2. STUB.

    python scripts/smoke_store.py

Load sample_manifest.json (doc id fixsample001) -> embed -> upsert ->
query "validation rules" -> print top 5 with content_type.
Also how M3 verifies the index is populated and that scores are 0-1 similarity.
"""
from __future__ import annotations
import sys


def main(argv: list[str] | None = None) -> int:
    raise NotImplementedError("M2: scripts/smoke_store.py")


if __name__ == "__main__":
    sys.exit(main())
