"""Stage 1: Markdown extraction via markdown-it-py — owner: M1. STUB.

Cut-line #1: drop this and go PDF-only if Day 1 runs late.
"""
from __future__ import annotations

from backend.models.core import Block


class MarkdownExtractor:
    format = "md"

    def extract(self, path: str) -> list[Block]:
        raise NotImplementedError("M1: parser/markdown_parser.MarkdownExtractor.extract")
