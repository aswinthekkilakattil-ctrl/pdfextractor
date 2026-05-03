"""
Clean full-text extraction from exam PDFs using PyMuPDF.
Produces a single string with [PAGE N] markers, ready for LLM consumption.
"""
from __future__ import annotations

import re
from pathlib import Path

import fitz  # PyMuPDF


def extract_full_text(pdf_path: Path) -> str:
    """
    Extract all text from a PDF, page by page.
    Each page is preceded by a [PAGE N] marker.
    Returns a single string suitable for sending to an LLM.
    """
    doc = fitz.open(str(pdf_path))
    pages: list[str] = []

    for page_num in range(len(doc)):
        page = doc[page_num]

        # "text" mode: plain text preserving reading order
        raw = page.get_text("text")

        # Normalise line endings and collapse runs of blank lines
        raw = re.sub(r"\r\n", "\n", raw)
        raw = re.sub(r"\r", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        raw = raw.strip()

        if raw:
            pages.append(f"[PAGE {page_num + 1}]\n{raw}")

    doc.close()
    return "\n\n".join(pages)
