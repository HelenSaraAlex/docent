"""Confluence storage-format HTML -> Markdown, stdlib only (12_MEM_B.MD §P2). Owner: B.

Deliberately NOT a new dependency (html2text / markdownify / BeautifulSoup are all
one `pip install` away, but the doc is explicit: "NO new dependency"). `html.parser`
is stdlib and good enough for the block/inline tags Confluence actually emits.

Confluence-specific macro tags (`ac:structured-macro`, `ac:layout`, ...) are not
specially rendered — their text content still comes through, just without the
macro's visual chrome. That is an acceptable simplification for a v1: the goal is
that a *real text edit* changes the resulting markdown (and therefore content_hash),
not that every macro renders pixel-perfect.
"""
from __future__ import annotations

from html.parser import HTMLParser

_BLOCK_TAGS = {"p", "div", "table", "tr", "ul", "ol", "blockquote", "pre",
               "h1", "h2", "h3", "h4", "h5", "h6"}
_SKIP_CONTENT_TAGS = {"script", "style"}
_HEADING_PREFIX = {"h1": "# ", "h2": "## ", "h3": "### ",
                   "h4": "#### ", "h5": "##### ", "h6": "###### "}


class _MdBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._list_stack: list[str] = []       # "ul" | "ol"
        self._list_item_idx: list[int] = []
        self._skip_depth = 0
        self._link_href: str | None = None
        self._pre_depth = 0

    # ---- helpers --------------------------------------------------------- #

    def _write(self, text: str) -> None:
        if text:
            self.out.append(text)

    def _newline(self, n: int = 1) -> None:
        # Collapse: never stack more than one blank line.
        while self.out and self.out[-1] == "\n" and n <= 1:
            if self.out[-1] == "\n":
                break
        self._write("\n" * n)

    # ---- HTMLParser hooks -------------------------------------------------#

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_CONTENT_TAGS:
            self._skip_depth += 1
            return
        if tag in ("br",):
            self._write("\n")
        elif tag in _HEADING_PREFIX:
            self._newline(2)
            self._write(_HEADING_PREFIX[tag])
        elif tag == "p" or tag == "div":
            self._newline(2)
        elif tag in ("strong", "b"):
            self._write("**")
        elif tag in ("em", "i"):
            self._write("*")
        elif tag == "code" and self._pre_depth == 0:
            self._write("`")
        elif tag == "pre":
            self._pre_depth += 1
            self._newline(2)
            self._write("```\n")
        elif tag == "ul":
            self._newline(2)
            self._list_stack.append("ul")
        elif tag == "ol":
            self._newline(2)
            self._list_stack.append("ol")
            self._list_item_idx.append(0)
        elif tag == "li":
            self._newline(1)
            depth = max(0, len(self._list_stack) - 1)
            indent = "  " * depth
            if self._list_stack and self._list_stack[-1] == "ol":
                self._list_item_idx[-1] += 1
                self._write(f"{indent}{self._list_item_idx[-1]}. ")
            else:
                self._write(f"{indent}- ")
        elif tag == "a":
            href = next((v for k, v in attrs if k == "href"), None)
            self._link_href = href
            self._write("[")
        elif tag == "blockquote":
            self._newline(2)
            self._write("> ")
        elif tag == "tr":
            self._newline(1)
        elif tag == "td" or tag == "th":
            self._write("| ")
        elif tag == "hr":
            self._newline(2)
            self._write("---")
            self._newline(2)

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_CONTENT_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag in _HEADING_PREFIX or tag in ("p", "div", "blockquote"):
            self._newline(2)
        elif tag in ("strong", "b"):
            self._write("**")
        elif tag in ("em", "i"):
            self._write("*")
        elif tag == "code" and self._pre_depth == 0:
            self._write("`")
        elif tag == "pre":
            self._pre_depth = max(0, self._pre_depth - 1)
            self._write("\n```")
            self._newline(2)
        elif tag in ("ul", "ol"):
            if self._list_stack:
                self._list_stack.pop()
            if tag == "ol" and self._list_item_idx:
                self._list_item_idx.pop()
            self._newline(2)
        elif tag == "a":
            href = self._link_href or ""
            self._write(f"]({href})")
            self._link_href = None
        elif tag == "tr":
            self._newline(1)
        elif tag == "table":
            self._newline(2)

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._pre_depth:
            self._write(data)
            return
        # Collapse interior whitespace, but preserve a single leading/trailing
        # space so words don't glue together across a tag boundary
        # (e.g. "<a>foo</a> bar" must not become "foobar").
        collapsed = " ".join(data.split())
        if not collapsed:
            return
        if data[:1].isspace() and self.out and not self.out[-1].endswith(("\n", " ")):
            collapsed = " " + collapsed
        if data[-1:].isspace():
            collapsed = collapsed + " "
        self._write(collapsed)


def html_to_md(html: str) -> str:
    """Best-effort HTML -> Markdown. Never raises — a macro this doesn't understand
    just contributes its text content, which is what makes `content_hash` track real
    text edits instead of markup churn."""
    if not html or not html.strip():
        return ""
    builder = _MdBuilder()
    try:
        builder.feed(html)
        builder.close()
    except Exception:      # noqa: BLE001 — malformed storage-format HTML must not crash a sync
        return " ".join(html.split())
    text = "".join(builder.out)
    # Normalize blank-line runs to at most one blank line between blocks.
    lines = [ln.rstrip() for ln in text.splitlines()]
    out: list[str] = []
    blank = 0
    for ln in lines:
        if ln == "":
            blank += 1
            if blank <= 1:
                out.append(ln)
        else:
            blank = 0
            out.append(ln)
    return "\n".join(out).strip() + "\n"
