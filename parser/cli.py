"""Print a parsed section tree (or the raw block stream) for a file — owner: M1.

    python -m parser.cli path/to/doc.pdf --tree      # indented heading tree + unit counts
    python -m parser.cli path/to/doc.pdf --blocks    # kind|level|page|first 80 chars per block
    python -m parser.cli path/to/doc.pdf --units     # every unit with its heuristic type
    python -m parser.cli path/to/doc.pdf --json out.json   # write the manifest

This is M1's CP1 (D1 13:00) proof: PDF -> section tree printed for the real demo PDF.
Run --blocks fifty times a day; without it you are debugging blind.
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from backend.models.core import DocumentManifest, Section, iter_units
from backend.models.ids import content_hash as make_content_hash
from parser.base import EXTRACTORS, parse_document
from parser.segmenter import SOFT_MAX_TOKENS, heuristic_type


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m parser.cli",
                                 description="Parse a document and inspect the result.")
    ap.add_argument("path")
    ap.add_argument("--tree", action="store_true", help="indented section tree (default)")
    ap.add_argument("--blocks", action="store_true", help="raw stage-1 block stream")
    ap.add_argument("--units", action="store_true", help="every semantic unit")
    ap.add_argument("--json", metavar="OUT", help="write the manifest JSON to OUT")
    ap.add_argument("-v", "--verbose", action="store_true", help="parser log lines")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s %(message)s")

    path = Path(args.path)
    if not path.exists():
        print(f"no such file: {path}", file=sys.stderr)
        return 2

    if args.blocks:
        return _blocks(str(path))

    t0 = time.perf_counter()
    try:
        manifest = parse_document(str(path), document_id="clidoc", title=path.stem,
                                  checksum=make_content_hash(path.name), domain="cli")
    except ValueError as e:
        print(f"{e}", file=sys.stderr)
        return 2
    took = (time.perf_counter() - t0) * 1000

    if args.units:
        _units(manifest)
    if args.tree or not (args.units or args.json):
        _tree(manifest)
    if args.json:
        Path(args.json).write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        print(f"\nmanifest -> {args.json}")

    units = iter_units(manifest)
    over = [u for u in units if u.token_count > SOFT_MAX_TOKENS]
    print(f"\n{len(_flat(manifest.sections))} sections · {len(units)} units · "
          f"{sum(u.token_count for u in units)} tokens · {took:.0f} ms")
    if over:
        print(f"{len(over)} unit(s) over the {SOFT_MAX_TOKENS}-token soft cap "
              f"(max {max(u.token_count for u in over)}) — unsplittable, check them")
    return 0


# --------------------------------------------------------------------------- #
def _blocks(path: str) -> int:
    ext = Path(path).suffix.lower()
    if ext not in EXTRACTORS:
        print(f"Unsupported format: {ext}", file=sys.stderr)
        return 2
    blocks = EXTRACTORS[ext].extract(path)
    for b in blocks:
        lvl = b.level_hint if b.level_hint is not None else "-"
        first = " ".join(b.text.split())[:80]
        print(f"{b.order_index:>4} {b.kind:<10} L{lvl!s:<2} p{b.page or 0:<3} {first}")
    kinds: dict[str, int] = {}
    for b in blocks:
        kinds[b.kind] = kinds.get(b.kind, 0) + 1
    print(f"\n{len(blocks)} blocks: " + ", ".join(f"{k}={v}" for k, v in sorted(kinds.items())))
    return 0


def _tree(manifest: DocumentManifest) -> None:
    print(f"{manifest.title}  [{manifest.source_format}]  id={manifest.id}")

    def walk(sections: list[Section], depth: int = 0) -> None:
        for s in sections:
            tokens = sum(u.token_count for u in s.units)
            bar = "  " * depth + ("└─ " if depth else "")
            counts = f"{len(s.units)} unit(s), {tokens} tok" if s.units else "—"
            print(f"{bar}[{s.level}] {s.heading[:66]:<66} {counts}")
            walk(s.children, depth + 1)

    walk(manifest.sections)


def _units(manifest: DocumentManifest) -> None:
    for u in iter_units(manifest):
        guess = heuristic_type(u.content, u.block_kind).value
        head = " ".join(u.content.split())[:100]
        print(f"{u.order_index:>4} {u.id} {u.block_kind:<10} {guess:<15} "
              f"p{u.page or 0:<3} {u.token_count:>4}tok  {u.section_path}\n      {head}")


def _flat(sections: list[Section]) -> list[Section]:
    out: list[Section] = []
    for s in sections:
        out.append(s)
        out.extend(_flat(s.children))
    return out


if __name__ == "__main__":
    sys.exit(main())
