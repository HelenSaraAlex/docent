"""Stage 1: PDF extraction via PyMuPDF — owner: M1. PRIMARY FORMAT.

Emits `Block`s, never raw text. Structural signals, in the order they are trusted:

1. `page.find_tables()` runs FIRST and its bboxes mask the text layer, so a table is
   never emitted twice (once as a table, once as garbage prose).
2. Clause numbering (`2.3.1 Value date`) beats every font heuristic. Real banking PDFs
   number clauses in body-sized bold text, so font-only detection misses them — that is
   design doc §15 risk 1, and this regex is the mitigation.
3. Font size / weight, relative to the document's *modal* body size (character-weighted,
   so long paragraphs define "body" and a big cover-page title cannot).

Everything else (callouts, list items, monospace code, running headers/footers) is line
level and cheap. Nothing here calls an LLM or an embedding model.
"""
from __future__ import annotations

import logging
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import fitz  # PyMuPDF

from backend.models.core import Block

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# line-level patterns
# --------------------------------------------------------------------------- #

# "2 Scope", "2.3 Value date", "2.3.1 Banking day" — up to six levels deep.
CLAUSE_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,5})\.?\s+(\S.*)$")
# "Annex A", "Appendix 2", "Section 4", "Article 12", "Chapter III" -> always level 1.
FRONTMATTER_RE = re.compile(
    r"^\s*(Annex|Appendix|Section|Article|Chapter|Part|Schedule)\s+([A-Z0-9]|[IVXLC]+)\b")
CALLOUT_RE = re.compile(r"^\s*(Note|Warning|Caution|Important|NB|Attention)\s*[:.\-—]", re.I)
LIST_RE = re.compile(r"^\s*([-•▪◦*]|\(?[a-z]\)|\(?[ivxlc]+\)|\d+[.)])\s+")
PAGE_NUM_RE = re.compile(
    r"^\s*(?:page\s*)?\d{1,4}(?:\s*(?:/|of|-)\s*\d{1,4})?\s*$", re.I)
# PDF text layers carry typographic ligatures; left in place they poison both retrieval
# ("beneﬁciary" never matches "beneficiary") and every citation shown on screen.
LIGATURES = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl",
                           "ﬅ": "ft", "ﬆ": "st", "’": "'", "‘": "'",
                           "“": '"', "”": '"', "­": ""})
MONO_RE = re.compile(r"courier|mono|consol", re.I)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.;:])\s+(?=[A-Z])")

HEADING_SIZE_RATIO = 1.15        # size > body * this  -> heading
MAX_HEADING_CHARS = 120          # a "heading" longer than this is prose
LONG_CLAUSE_CHARS = 180          # numbered clause longer than this: heading + body split
PARAGRAPH_GAP_FACTOR = 1.5       # vertical gap > this * median line height -> new block
HEADER_FOOTER_PAGE_FRACTION = 0.6
MAX_LEVEL = 6


def _join(parts: list[str]) -> str:
    """Join visual lines into one paragraph, healing hyphenated line breaks."""
    out: list[str] = []
    for t in parts:
        t = t.strip()
        if not t:
            continue
        if out and out[-1].endswith("-") and t[:1].islower():
            out[-1] = out[-1][:-1] + t          # "docu-\nmentation" -> "documentation"
            continue
        out.append(t)
    return " ".join(out).strip()


def _reads_as_sentence(text: str) -> bool:
    """A numbered line that ends in a full stop is a clause body, not a section title.

    Without this, `2.1 Beneficiary means the party identified as ...` would exist only as
    a heading — and headings are not units, so the definition would be uncitable.
    """
    t = text.rstrip()
    return t.endswith((".", ";", ":")) or len(t) > MAX_HEADING_CHARS


def _short_heading(clause: str, text: str) -> str:
    """`2.1 Beneficiary means the party identified in ...` -> a citable one-line heading."""
    rest = text[len(clause):].strip() if clause and text.startswith(clause) else text
    rest = rest.lstrip(". ")
    first = SENTENCE_SPLIT_RE.split(rest)[0]
    if len(first) > 64:
        first = first[:64].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return f"{clause} {first}".strip()


@dataclass
class _Line:
    """One visual line of text plus the style facts we classify on."""
    page: int
    text: str
    size: float
    bold: bool
    font: str
    x0: float
    y0: float
    y1: float
    kind: str = "paragraph"
    level_hint: int | None = None
    heading_text: str = ""       # for a long numbered clause: the short heading part
    body_text: str = ""          # ...and the paragraph that follows it
    consumed: bool = False       # folded into a preceding clause body
    style: dict = field(default_factory=dict)


class PdfExtractor:
    format = "pdf"

    def extract(self, path: str) -> list[Block]:
        doc = fitz.open(path)
        try:
            lines, table_blocks = self._harvest(doc)
        finally:
            doc.close()

        if not lines and not table_blocks:
            log.warning("[parser] no extractable text in %s — scanned PDF? (no OCR in scope)", path)

        body_size = self._body_size(lines)
        drop = self._running_lines(lines)
        lines = [ln for ln in lines if ln.text.strip() and ln.text.strip() not in drop
                 and not PAGE_NUM_RE.match(ln.text)]

        lines.sort(key=lambda l: (l.page, round(l.y0, 1), l.x0))
        median_h = self._median_line_height(lines)

        heading_sizes = self._classify(lines, body_size)
        self._assign_font_levels(lines, heading_sizes)
        self._fold_clause_bodies(lines, body_size, median_h)

        blocks = self._merge([ln for ln in lines if not ln.consumed], median_h)
        blocks.extend(table_blocks)
        # Tables were collected per page with their own y position, so one sort on
        # (page, y, x) puts everything back into reading order.
        blocks.sort(key=lambda b: (b.page or 0,
                                   b.style_hints.get("bbox", (0, 0, 0, 0))[1],
                                   b.style_hints.get("bbox", (0, 0, 0, 0))[0]))
        for i, b in enumerate(blocks):
            b.order_index = i
        log.info("[parser] %s -> %d blocks (body_size=%.1f, %d tables, %d running lines dropped)",
                 path, len(blocks), body_size, len(table_blocks), len(drop))
        return blocks

    # ------------------------------------------------------------------ #
    # pass 1: tables (which mask text) + line harvesting
    # ------------------------------------------------------------------ #
    def _harvest(self, doc) -> tuple[list[_Line], list[Block]]:
        lines: list[_Line] = []
        tables: list[Block] = []

        for pno, page in enumerate(doc, start=1):
            table_bboxes: list[fitz.Rect] = []
            for tbl in self._find_tables(page):
                md, bbox = self._table_markdown(tbl)
                if not md:
                    continue
                table_bboxes.append(fitz.Rect(bbox))
                tables.append(Block(text=md, kind="table", page=pno,
                                    style_hints={"bbox": tuple(round(float(v), 1) for v in bbox)}))

            try:
                raw = page.get_text("dict")
            except Exception as e:      # noqa: BLE001 — one broken page must not kill the doc
                log.warning("[parser] page %d unreadable: %s", pno, e)
                continue

            for blk in raw.get("blocks", []):
                if blk.get("type") != 0:            # 1 == image
                    continue
                for ln in blk.get("lines", []):
                    rec = self._line_record(ln, pno)
                    if rec is None:
                        continue
                    if self._masked(rec, table_bboxes):
                        continue
                    lines.append(rec)
        return lines, tables

    @staticmethod
    def _find_tables(page) -> list:
        try:
            return list(page.find_tables().tables)
        except Exception as e:          # noqa: BLE001 — table finder is best-effort
            log.debug("[parser] find_tables failed on a page: %s", e)
            return []

    @staticmethod
    def _table_markdown(tbl) -> tuple[str, tuple[float, float, float, float]]:
        try:
            rows = tbl.extract()
        except Exception as e:          # noqa: BLE001
            log.debug("[parser] table extract failed: %s", e)
            return "", (0, 0, 0, 0)
        rows = [[(c or "").replace("\n", " ").replace("|", "\\|").strip() for c in r]
                for r in rows if any((c or "").strip() for c in r)]
        if len(rows) < 2:
            return "", (0, 0, 0, 0)
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        head, *body = rows
        out = ["| " + " | ".join(head) + " |",
               "| " + " | ".join(["---"] * width) + " |"]
        out += ["| " + " | ".join(r) + " |" for r in body]
        return "\n".join(out), tuple(float(v) for v in tbl.bbox)

    @staticmethod
    def _line_record(ln: dict, pno: int) -> _Line | None:
        spans = [s for s in ln.get("spans", []) if (s.get("text") or "").strip()]
        if not spans:
            return None
        text = "".join(s.get("text", "") for s in spans).translate(LIGATURES)
        text = re.sub(r"[ \t\xa0]+", " ", text).strip()
        if not text:
            return None
        biggest = max(spans, key=lambda s: (s.get("size", 0), len(s.get("text", ""))))
        size = round(float(biggest.get("size", 0.0)), 1)
        font = str(biggest.get("font", ""))
        bold = bool(int(biggest.get("flags", 0)) & 2 ** 4) or "bold" in font.lower()
        bbox = tuple(round(float(v), 1) for v in ln.get("bbox", (0, 0, 0, 0)))
        return _Line(page=pno, text=text, size=size, bold=bold, font=font,
                     x0=bbox[0], y0=bbox[1], y1=bbox[3],
                     style={"size": size, "bold": bold, "font": font, "bbox": bbox})

    @staticmethod
    def _masked(rec: _Line, table_bboxes: list) -> bool:
        """True if >50% of the line's area sits inside a table we already emitted."""
        if not table_bboxes:
            return False
        line = fitz.Rect(rec.style["bbox"])
        area = abs(line.get_area())
        if area <= 0:
            return False
        for tb in table_bboxes:
            inter = fitz.Rect(line) & tb
            if not inter.is_empty and abs(inter.get_area()) / area > 0.5:
                return True
        return False

    # ------------------------------------------------------------------ #
    # document-level statistics
    # ------------------------------------------------------------------ #
    @staticmethod
    def _body_size(lines: list[_Line]) -> float:
        """Modal rounded span size, weighted by characters — long prose defines 'body'."""
        weight: Counter = Counter()
        for ln in lines:
            weight[ln.size] += len(ln.text)
        if not weight:
            return 10.0
        return max(weight.items(), key=lambda kv: (kv[1], -kv[0]))[0]

    @staticmethod
    def _running_lines(lines: list[_Line]) -> set[str]:
        """Text appearing as the first or last line on >60% of pages = header/footer.

        Digits are masked before counting so "Page 3 of 40" and "Page 4 of 40" count as
        the same running line.
        """
        by_page: dict[int, list[_Line]] = defaultdict(list)
        for ln in lines:
            by_page[ln.page].append(ln)
        if len(by_page) < 3:            # too few pages to infer anything
            return set()
        seen: Counter = Counter()
        for page_lines in by_page.values():
            page_lines.sort(key=lambda l: l.y0)
            for ln in (page_lines[0], page_lines[-1]):
                t = ln.text.strip()
                if t:
                    seen[re.sub(r"\d+", "#", t)] += 1
        threshold = len(by_page) * HEADER_FOOTER_PAGE_FRACTION
        masks = {m for m, n in seen.items() if n > threshold}
        if not masks:
            return set()
        return {ln.text.strip() for ln in lines
                if re.sub(r"\d+", "#", ln.text.strip()) in masks}

    # ------------------------------------------------------------------ #
    # pass 2: per-line classification
    # ------------------------------------------------------------------ #
    def _classify(self, lines: list[_Line], body: float) -> list[float]:
        heading_sizes: set[float] = set()
        for ln in lines:
            t = ln.text.strip()

            # (1) clause number wins over font
            m = CLAUSE_RE.match(t)
            if m and self._is_clause(m):
                number, rest = m.group(1), m.group(2).strip()
                ln.kind = "heading"
                ln.level_hint = min(number.count(".") + 1, MAX_LEVEL)
                ln.style["clause"] = number
                if len(t) > LONG_CLAUSE_CHARS:
                    # A numbered clause that *is* a paragraph: keep the number as the
                    # section heading and keep the full sentence as citable body text.
                    first = SENTENCE_SPLIT_RE.split(rest)[0]
                    ln.heading_text = f"{number} {first[:MAX_HEADING_CHARS].rstrip()}"
                    ln.body_text = t
                else:
                    ln.heading_text = f"{number} {rest}"
                continue

            if FRONTMATTER_RE.match(t) and len(t) <= MAX_HEADING_CHARS:
                ln.kind, ln.level_hint, ln.heading_text = "heading", 1, t
                continue

            # (2) explicit prose markers
            if CALLOUT_RE.match(t):
                ln.kind = "callout"
                continue
            if MONO_RE.search(ln.font):
                ln.kind = "code"
                continue
            lm = LIST_RE.match(t)
            if lm:
                ln.kind = "list_item"
                ln.style["marker"] = lm.group(1)
                continue

            # (3) font, relative to body
            big = ln.size > body * HEADING_SIZE_RATIO
            emphatic = (ln.bold and ln.size >= body and len(t) < MAX_HEADING_CHARS
                        and not t.endswith("."))
            if (big and len(t) < MAX_HEADING_CHARS * 2) or emphatic:
                ln.kind, ln.heading_text = "heading", t
                heading_sizes.add(ln.size)
        return sorted(heading_sizes, reverse=True)

    @staticmethod
    def _is_clause(m: re.Match) -> bool:
        """Guard the clause regex against prose that merely starts with a number.

        A dotted number (`2.3`) is trusted outright — nothing else looks like that at the
        start of a line. A bare number has to look like a title: starts with a letter, is
        not a measurement, and does not read as a sentence.
        """
        number, rest = m.group(1), m.group(2).strip()
        if not rest or not rest[:1].isalpha():
            return False
        if "." in number:
            return True
        if re.match(r"^(?:%|EUR|USD|GBP|days?|hours?|working|business)\b", rest, re.I):
            return False
        return len(rest) <= MAX_HEADING_CHARS and not rest.endswith(".")

    def _fold_clause_bodies(self, lines: list[_Line], body: float, median_h: float) -> None:
        """A numbered clause in body text is a *section whose body is its own first line*.

        `2.1 Beneficiary means the party identified in the instruction ...` is both the
        heading of clause 2.1 and the rule you have to be able to cite. Emitting only a
        heading loses the text; emitting only a paragraph loses the tree. So the clause
        keeps a short heading and the full sentence is re-emitted as verbatim body.

        A clause that is set bold or larger than body text is a real title and is left
        alone — its body is the paragraphs that follow it.
        """
        for i, ln in enumerate(lines):
            if ln.kind != "heading" or "clause" not in ln.style or ln.consumed:
                continue
            if ln.bold or ln.size > body:
                continue                                # a genuine title
            parts = [ln.text]
            prev = ln
            for nx in lines[i + 1:]:
                if (nx.consumed or nx.page != prev.page or nx.kind != "paragraph"
                        or abs(nx.size - ln.size) > 0.2
                        or (nx.y0 - prev.y1) > PARAGRAPH_GAP_FACTOR * median_h):
                    break
                parts.append(nx.text)
                nx.consumed = True
                prev = nx
            if len(parts) == 1 and not _reads_as_sentence(ln.text):
                continue                                # short standalone numbered title
            full = _join(parts)
            ln.body_text = full
            ln.heading_text = _short_heading(ln.style.get("clause", ""), full)

    @staticmethod
    def _median_line_height(lines: list[_Line]) -> float:
        heights = [abs(l.y1 - l.y0) for l in lines if l.y1 > l.y0]
        return statistics.median(heights) if heights else 12.0

    @staticmethod
    def _assign_font_levels(lines: list[_Line], heading_sizes: list[float]) -> None:
        """Map distinct heading font sizes descending onto levels 1..6."""
        ranks = {size: min(i + 1, MAX_LEVEL) for i, size in enumerate(heading_sizes)}
        for ln in lines:
            if ln.kind == "heading" and ln.level_hint is None:
                ln.level_hint = ranks.get(ln.size, 1)

    # ------------------------------------------------------------------ #
    # pass 3: line stream -> block stream
    # ------------------------------------------------------------------ #
    def _merge(self, lines: list[_Line], median_h: float) -> list[Block]:
        out: list[Block] = []
        buf: list[_Line] = []
        buf_kind = ""

        def flush() -> None:
            nonlocal buf, buf_kind
            if buf:
                out.append(self._to_block(buf, buf_kind))
            buf, buf_kind = [], ""

        prev: _Line | None = None
        for ln in lines:
            new_page = prev is not None and ln.page != prev.page
            gap_break = (prev is not None and not new_page
                         and (ln.y0 - prev.y1) > PARAGRAPH_GAP_FACTOR * median_h)

            if ln.kind == "heading":
                flush()
                out.append(Block(text=ln.heading_text or ln.text, kind="heading",
                                 level_hint=ln.level_hint, page=ln.page,
                                 style_hints=dict(ln.style)))
                if ln.body_text:
                    out.append(Block(text=ln.body_text, kind="paragraph", page=ln.page,
                                     style_hints=dict(ln.style)))
                prev = ln
                continue

            # A list item's wrapped continuation is indented and unmarked: keep it with
            # its bullet instead of opening a stray paragraph.
            continuation = (buf_kind == "list_item" and ln.kind == "paragraph"
                            and not gap_break and not new_page and ln.x0 > buf[-1].x0 + 1)
            mergeable = (ln.kind == buf_kind and not gap_break and not new_page
                         and ln.kind in ("paragraph", "code"))
            # A callout runs until the next blank line: "Warning:" plus its explanation is
            # one unit, which is what makes it quotable in the UI.
            callout_body = (buf_kind == "callout" and ln.kind == "paragraph"
                            and not gap_break and not new_page)

            if buf and (continuation or mergeable or callout_body):
                buf.append(ln)
            else:
                flush()
                buf, buf_kind = [ln], ln.kind
            prev = ln
        flush()
        return out

    @staticmethod
    def _to_block(buf: list[_Line], kind: str) -> Block:
        texts = [ln.text for ln in buf]
        text = "\n".join(texts).strip() if kind == "code" else _join(texts)
        style = dict(buf[0].style)
        if len(buf) > 1:
            first, last = buf[0].style["bbox"], buf[-1].style["bbox"]
            style["bbox"] = (first[0], first[1], max(first[2], last[2]), last[3])
        return Block(text=text, kind=kind or "paragraph", page=buf[0].page, style_hints=style)
