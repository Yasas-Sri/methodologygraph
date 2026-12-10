"""Fallback parser: blocks from PyMuPDF's text dictionary, headings from font size, weight and
numbering (extraction-pipeline.md E2). Lower quality than Docling, so it always warns."""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

from methodgraph_worker.models.generated.document import Document as NormalizedDocument
from methodgraph_worker.parsers.base import (
    CancelledFn,
    ProgressFn,
    file_not_found,
    parser_failed,
    pdf_encrypted,
    pdf_no_text,
)
from methodgraph_worker.parsers.structure import CAPTION, Builder, looks_like_equation, pdf_metadata
from methodgraph_worker.parsers.text import join_lines
from methodgraph_worker.protocol import Cancelled

_BOLD, _MONO = 16, 8


@dataclass
class _Raw:
    """One PyMuPDF text block, before classification."""

    page: int
    bbox: tuple[float, float, float, float]
    text: str
    size: float  # dominant font size, by characters
    bold: bool
    mono: bool
    n_lines: int


def _raw_blocks(page: Any, pno: int) -> list[_Raw]:
    out = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        lines = ["".join(s["text"] for s in ln["spans"]) for ln in b["lines"]]
        spans = [s for ln in b["lines"] for s in ln["spans"] if s["text"].strip()]
        text = join_lines(lines)
        if not spans or not text or text.isdigit():  # empty, or a bare page number
            continue
        chars: Counter[float] = Counter()
        bold = mono = 0
        for s in spans:
            n = len(s["text"].strip())
            chars[round(s["size"] * 2) / 2] += n
            bold += n if s["flags"] & _BOLD or "Bold" in s["font"] else 0
            mono += n if s["flags"] & _MONO else 0
        total = sum(chars.values())
        out.append(
            _Raw(
                pno, tuple(b["bbox"]), text, chars.most_common(1)[0][0], bold > total / 2, mono > total / 2, len(lines)
            )
        )
    return out


def _is_heading(r: _Raw, body: float) -> bool:
    if r.n_lines > 3 or len(r.text) > 150 or r.text.endswith((".", ",", ";")) or CAPTION.match(r.text):
        return False
    return r.size >= body + 1 or (r.bold and r.size >= body - 0.5)


class PyMuPDFParser:
    name = "pymupdf"
    version = f"0.1+pymupdf{pymupdf.VersionBind}"

    def parse(self, pdf_path: Path, on_progress: ProgressFn, cancelled: CancelledFn) -> NormalizedDocument:
        try:
            data = pdf_path.read_bytes()
            doc = pymupdf.open(stream=data, filetype="pdf")
        except FileNotFoundError as e:
            raise file_not_found(pdf_path) from e
        except Exception as e:  # PyMuPDF raises several types for broken files
            raise parser_failed(str(e)) from e
        if doc.needs_pass:
            raise pdf_encrypted()

        raw: list[_Raw] = []
        for pno in range(1, doc.page_count + 1):
            if cancelled():
                raise Cancelled()
            raw.extend(_raw_blocks(doc[pno - 1], pno))
            on_progress(pno, doc.page_count, f"page {pno}/{doc.page_count}")
        if not raw:
            raise pdf_no_text()

        sizes: Counter[float] = Counter()
        for r in raw:
            sizes[r.size] += len(r.text)
        body = sizes.most_common(1)[0][0]
        # The title: the leading page-1 blocks in a font size no later block uses.
        top = raw[0].size
        n_title = next((i for i, r in enumerate(raw) if r.size != top), len(raw))
        if top <= body + 1 or raw[0].page != 1 or any(r.size >= top for r in raw[n_title:]):
            n_title = 0

        b = Builder()
        for i, r in enumerate(raw):
            if i < n_title:
                hint = "title"
            elif _is_heading(r, body):
                hint = "heading"
            elif r.mono or looks_like_equation(r.text, r.n_lines):
                hint = "equation"
            else:
                hint = "paragraph"
            b.add(hint, r.text, r.page, r.bbox)

        meta_title, authors = pdf_metadata(doc.metadata)
        return NormalizedDocument.model_validate(
            b.document(
                sha256=hashlib.sha256(data).hexdigest(),
                filename=pdf_path.name,
                page_count=doc.page_count,
                parser={"name": self.name, "version": self.version},
                meta_title=meta_title,
                authors=authors,
                warnings=[
                    {
                        "code": "fallback_parser",
                        "message": "Parsed with PyMuPDF: headings, equations and tables may be "
                        "less accurate than with Docling.",
                        "page": None,
                    }
                ],
            )
        )
