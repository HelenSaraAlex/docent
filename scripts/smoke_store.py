"""CP1 proof for the write path. Owner: M2.

    python scripts/smoke_store.py [query...]

Loads the sample fixture manifest (doc id `fixsample001`) -> enriches (cache /
heuristic) -> embeds -> upserts -> queries -> prints the top hits with their
content_type. Also how M3 verifies the index is populated and that scores are
0-1 similarities rather than raw distances.

Run `python scripts/make_fixtures.py` first.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import settings                        # noqa: E402
from backend.models.core import iter_units                  # noqa: E402
from backend.services import manifest_store                 # noqa: E402
from embeddings.base import embed_text, get_provider        # noqa: E402
from enrichment.enricher import enrich_units                # noqa: E402
from vector_store.base import get_store                     # noqa: E402

FIXTURE_DOC_ID = "fixsample001"
DEFAULT_QUERY = "validation rules"
TOP_N = 5


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    argv = list(argv if argv is not None else sys.argv[1:])
    question = " ".join(argv) or DEFAULT_QUERY

    if not manifest_store.exists(FIXTURE_DOC_ID):
        print(f"! no manifest for {FIXTURE_DOC_ID} — run: python scripts/make_fixtures.py")
        return 1

    m = manifest_store.read(FIXTURE_DOC_ID)
    units = iter_units(m)
    print(f"manifest {m.id!r} {m.title!r}: {len(units)} units, format={m.source_format}")

    enrich_units(units)

    provider = get_provider()
    store = get_store()
    print(f"provider={provider.name} dim={provider.dim} enrich_enabled={settings.enrich_enabled}")

    vectors = provider.embed([embed_text(u) for u in units])
    store.upsert(units, vectors, {"title": m.title, "domain": m.domain,
                                  "source_format": m.source_format})
    stored = store.list_unit_ids(FIXTURE_DOC_ID)
    print(f"upserted; collection holds {len(stored)} units for {FIXTURE_DOC_ID}")

    qvec = provider.embed([question])[0]
    hits = store.query(qvec, top_n=TOP_N, where={"document_id": FIXTURE_DOC_ID})

    print(f"\nquery: {question!r}  ->  {len(hits)} hits")
    for i, h in enumerate(hits, 1):
        md = h.metadata
        print(f"{i}. score={h.score:.3f}  [{md.get('content_type')}]  "
              f"{md.get('section_path')} — {md.get('heading')}")
        print(f"   {h.content[:110].replace(chr(10), ' ')}...")

    if not hits:
        print("! zero hits — check that the metadata filter key matches contract §6.1")
        return 1
    bad = [h.score for h in hits if not 0.0 <= h.score <= 1.0]
    if bad:
        print(f"! scores outside 0-1: {bad} — are you returning distance instead of similarity?")
        return 1

    typed = sum(1 for u in units if u.content_type.value != "Overview")
    print(f"\nOK  {typed}/{len(units)} units typed  ·  top score {hits[0].score:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
