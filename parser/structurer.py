"""Stage 2: block stream -> section tree — owner: M1.

Fold the flat block stream into a tree using heading levels and clause numbering
(e.g. 2.3.1). Numbered clauses become their own sections even without a heading
font change — that regex fallback is the mitigation for design doc §15 risk 1.

`build_tree` returns the tree **and** a `{section_id: [Block, ...]}` map, because
`Section` (frozen, contract §4) has nowhere to park blocks and stage 3 needs them.
Both values stay inside `parser/` — `parse_document()` is the only thing anyone else
imports, so this pair never crosses a person's boundary.
"""
from __future__ import annotations

import logging
import re

from backend.models.core import Block, Section
from backend.models.ids import section_id as make_section_id

log = logging.getLogger(__name__)

LEADING_NUMBER_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,5})\b")
PREAMBLE_HEADING = "Preamble"
PATH_SEP = " > "
MAX_PATH_TOKEN = 40
MAX_LEVEL = 6

# Tree-shape sanity limits (M1 plan, P1). Exceeding either means heading detection is
# over-firing — you get a 900-node tree of one-line sections and useless citations.
MAX_SANE_SECTIONS = 400
MIN_BLOCKS_PER_SECTION = 1.2

BlockMap = dict[str, list[Block]]


def build_tree(blocks: list[Block], document_id: str) -> tuple[list[Section], BlockMap]:
    """Flat blocks -> (root sections, per-section content blocks).

    Level jumps (h1 -> h3) are normalised to consecutive nesting: the tree never
    contains a gap, because `section_path` is a user-visible citation breadcrumb.
    """
    roots: list[Section] = []
    stack: list[Section] = []               # open ancestors, outermost first
    block_map: BlockMap = {}
    used_paths: set[str] = set()
    order = 0

    def open_section(heading: str, level_hint: int | None, clause: str | None) -> Section:
        nonlocal order
        # Normalise the level: whatever the extractor guessed, a section can only ever be
        # one deeper than its parent.
        target = max(1, min(int(level_hint or 1), MAX_LEVEL))
        while len(stack) >= target:
            stack.pop()
        level = len(stack) + 1
        token = _path_token(heading, clause)
        parent_path = stack[-1].path if stack else ""
        path = f"{parent_path}{PATH_SEP}{token}" if parent_path else token
        path = _dedupe(path, used_paths)
        sec = Section(id=make_section_id(document_id, path), heading=heading.strip(),
                      level=level, path=path, order_index=order)
        order += 1
        block_map[sec.id] = []
        if stack:
            stack[-1].children.append(sec)
        else:
            roots.append(sec)
        stack.append(sec)
        return sec

    for b in blocks:
        if b.kind == "heading" and b.text.strip():
            open_section(b.text, b.level_hint, (b.style_hints or {}).get("clause"))
            continue
        if not b.text.strip():
            continue
        if not stack:
            # Content before any heading: a synthetic level-1 section, so nothing is
            # dropped and every unit still has a citable path.
            open_section(PREAMBLE_HEADING, 1, None)
        block_map[stack[-1].id].append(b)

    _warn_if_absurd(roots, block_map)
    return roots, block_map


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _path_token(heading: str, clause: str | None) -> str:
    """Prefer the clause number ("2 > 2.3 > 2.3.1"); fall back to trimmed heading text."""
    if clause:
        return clause
    m = LEADING_NUMBER_RE.match(heading)
    if m:
        return m.group(1)
    token = " ".join(heading.split())[:MAX_PATH_TOKEN].strip()
    return token.replace(PATH_SEP.strip(), "-") or "section"


def _dedupe(path: str, used: set[str]) -> str:
    """Two sibling sections with the same heading would collide on `section_id`."""
    if path not in used:
        used.add(path)
        return path
    n = 2
    while f"{path} #{n}" in used:
        n += 1
    path = f"{path} #{n}"
    used.add(path)
    return path


def iter_sections(sections: list[Section]) -> list[Section]:
    """Depth-first, document order. Used by stage 3 and the CLI."""
    out: list[Section] = []

    def walk(s: Section) -> None:
        out.append(s)
        for c in s.children:
            walk(c)

    for s in sections:
        walk(s)
    return out


def _warn_if_absurd(roots: list[Section], block_map: BlockMap) -> None:
    sections = iter_sections(roots)
    if not sections:
        log.warning("[parser] no sections built — every block became preamble-less content")
        return
    density = sum(len(v) for v in block_map.values()) / len(sections)
    if len(sections) > MAX_SANE_SECTIONS or density < MIN_BLOCKS_PER_SECTION:
        log.warning("[parser] suspicious tree: %d sections, %.2f blocks/section — heading "
                    "detection is probably over-firing (raise HEADING_SIZE_RATIO to 1.25)",
                    len(sections), density)
