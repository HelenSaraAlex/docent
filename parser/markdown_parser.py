"""Stage 1: Markdown extraction via markdown-it-py — owner: M1.

Cut-line #1: drop this and go PDF-only if Day 1 runs late. It is kept because it gives a
five-second smoke-test path for stages 2-3 all through Day 2 — you can prove a parser fix
without waiting on a 40-page PDF.

Token -> Block mapping (contract §4 kinds):
  heading_open        -> heading (level from the h1..h6 tag)
  table_open..close   -> ONE table block, re-serialised as a pipe table
  fence / code_block  -> code
  blockquote          -> callout
  list_item           -> list_item (one block per item, marker in style_hints)
  paragraph           -> paragraph
"""
from __future__ import annotations

import logging

from markdown_it import MarkdownIt

from backend.models.core import Block

log = logging.getLogger(__name__)


class MarkdownExtractor:
    format = "md"

    def __init__(self) -> None:
        # commonmark + tables. NOT the "gfm-like" preset: it enables linkify, which needs
        # linkify-it-py, which is not in requirements.txt — and the contract froze that list.
        self._md = MarkdownIt("commonmark").enable("table")

    def extract(self, path: str) -> list[Block]:
        text = _read(path)
        tokens = self._md.parse(text)
        blocks: list[Block] = []
        stack: list[str] = []           # open containers: blockquote / list_item / table
        markers: list[str] = []
        table_rows: list[list[str]] = []
        row: list[str] | None = None
        in_table = False

        i = 0
        while i < len(tokens):
            t = tokens[i]
            ty = t.type

            # ---- tables: collect cells, emit one block at table_close ----
            if ty == "table_open":
                in_table, table_rows = True, []
                i += 1
                continue
            if ty == "table_close":
                md = _pipe_table(table_rows)
                if md:
                    blocks.append(Block(text=md, kind="table",
                                        style_hints={"rows": len(table_rows)}))
                in_table = False
                i += 1
                continue
            if in_table:
                if ty == "tr_open":
                    row = []
                elif ty == "tr_close":
                    if row:
                        table_rows.append(row)
                    row = None
                elif ty == "inline" and row is not None:
                    row.append(_flat(t.content))
                elif ty in ("th_open", "td_open") and row is not None and \
                        tokens[i + 1].type != "inline":
                    row.append("")          # empty cell: no inline token follows
                i += 1
                continue

            # ---- headings ----
            if ty == "heading_open":
                level = int(t.tag[1]) if t.tag[:1] == "h" and t.tag[1:].isdigit() else 1
                content = tokens[i + 1].content if i + 1 < len(tokens) else ""
                blocks.append(Block(text=_flat(content), kind="heading",
                                    level_hint=min(max(level, 1), 6),
                                    style_hints={"markup": t.markup}))
                i += 3 if i + 2 < len(tokens) else 1     # open, inline, close
                continue

            # ---- code ----
            if ty in ("fence", "code_block"):
                if t.content.strip():
                    blocks.append(Block(text=t.content.rstrip(), kind="code",
                                        style_hints={"info": t.info or ""}))
                i += 1
                continue

            # ---- containers ----
            if ty == "blockquote_open":
                stack.append("blockquote")
                i += 1
                continue
            if ty == "blockquote_close":
                _pop(stack, "blockquote")
                i += 1
                continue
            if ty == "list_item_open":
                stack.append("list_item")
                markers.append(t.markup or "-")
                i += 1
                continue
            if ty == "list_item_close":
                _pop(stack, "list_item")
                if markers:
                    markers.pop()
                i += 1
                continue

            # ---- prose ----
            if ty == "inline":
                content = _flat(t.content)
                if content:
                    blocks.append(Block(text=content, kind=_kind(stack),
                                        style_hints=({"marker": markers[-1]}
                                                     if stack and stack[-1] == "list_item"
                                                     and markers else {})))
                i += 1
                continue
            i += 1

        for n, b in enumerate(blocks):
            b.order_index = n
        log.info("[parser] %s -> %d blocks (markdown)", path, len(blocks))
        return blocks


# --------------------------------------------------------------------------- #
def _read(path: str) -> str:
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            with open(path, encoding=enc) as fh:
                return fh.read()
        except UnicodeDecodeError:
            continue
    raise ValueError(f"cannot decode {path} as text")


def _kind(stack: list[str]) -> str:
    if "list_item" in stack:
        return "list_item"
    if "blockquote" in stack:
        return "callout"
    return "paragraph"


def _pop(stack: list[str], name: str) -> None:
    for i in range(len(stack) - 1, -1, -1):
        if stack[i] == name:
            stack.pop(i)
            return


def _flat(text: str) -> str:
    """Markdown inline -> plain text, keeping the words and dropping the decoration."""
    return " ".join(text.replace("\n", " ").split()).strip()


def _pipe_table(rows: list[list[str]]) -> str:
    rows = [[c.replace("|", "\\|") for c in r] for r in rows if any(c.strip() for c in r)]
    if len(rows) < 1:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    head, *body = rows
    out = ["| " + " | ".join(head) + " |",
           "| " + " | ".join(["---"] * width) + " |"]
    out += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(out)
