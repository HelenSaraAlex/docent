"""Stage 1: PDF extraction via PyMuPDF — owner: M1. STUB. PRIMARY FORMAT.

Structural signals: font size/weight per span -> heading levels; block bbox ->
reading order; tables via page.find_tables(). Hardened first (design doc §15).
"""
from __future__ import annotations

from backend.models.core import Block


class PdfExtractor:
    format = "pdf"

    def extract(self, path: str) -> list[Block]:
        raise NotImplementedError("M1: parser/pdf_parser.PdfExtractor.extract")
