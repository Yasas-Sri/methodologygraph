"""Fallback parser: blocks from PyMuPDF's text dictionary, headings from font size, weight and
numbering (extraction-pipeline.md E2). Lower quality than Docling, so it always warns."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from methodgraph_worker.models.generated.document import Document as NormalizedDocument
from methodgraph_worker.parsers.base import CancelledFn, ProgressFn, parser_failed, pdf_encrypted, pdf_no_text
from methodgraph_worker.parsers.text import join_lines, level_of, normalize, role_of, slug, split_number
from methodgraph_worker.protocol import Cancelled, WorkerError

_CAPTION = re.compile(r"^(Figure|Fig\.|Table)\s*(\d+)\s*[:.]")
_EQ_NUMBER = re.compile(r"\((\d+)\)$")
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


@dataclass
class _Section:
    id: str
    heading: str
    number: str | None
    level: int
    parent_id: str | None
    role: str
    block_ids: list[str] = field(default_factory=list)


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
    if r.n_lines > 3 or len(r.text) > 150 or r.text.endswith((".", ",", ";")) or _CAPTION.match(r.text):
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
            raise WorkerError("file_not_found", f"No such file: {pdf_path.name}", retryable=False) from e
        except Exception as e:  # PyMuPDF raises several types for broken files
            raise parser_failed(str(e)) from e
        if doc.needs_pass:
            raise pdf_encrypted()

        raw: list[_Raw] = []
        for pno in range(1, doc.page_count + 1):
            page = doc[pno - 1]
            if cancelled():
                raise Cancelled()
            raw.extend(_raw_blocks(page, pno))
            on_progress(pno, doc.page_count, f"page {pno}/{doc.page_count}")
        if not raw:
            raise pdf_no_text()

        sha = hashlib.sha256(data).hexdigest()
        sections, blocks, title = self._structure(raw)
        meta = doc.metadata or {}
        meta_title = (meta.get("title") or "").strip()
        authors = [a.strip() for a in re.split(r",|;|\band\b", meta.get("author") or "") if a.strip()]
        text_of = {b["id"]: b["text"] for b in blocks}
        abstract = next((" ".join(text_of[i] for i in s.block_ids) for s in sections if s.role == "abstract"), None)
        return NormalizedDocument.model_validate(
            {
                "schema_version": "1.0",
                "document_id": f"doc_{sha[:16]}",  # the parse handler sets the project's doc_<x>
                "source": {
                    "kind": "pdf",
                    "sha256": sha,
                    "filename": pdf_path.name,
                    "page_count": doc.page_count,
                    "text_extractable": True,
                },
                "parser": {"name": self.name, "version": self.version},
                "metadata": {"title": title or meta_title or None, "authors": authors, "abstract": abstract or None},
                "sections": [s.__dict__ for s in sections],
                "blocks": blocks,
                "warnings": [
                    {
                        "code": "fallback_parser",
                        "message": "Parsed with PyMuPDF: headings, equations and tables may be "
                        "less accurate than with Docling.",
                        "page": None,
                    }
                ],
            }
        )

    def _structure(self, raw: list[_Raw]) -> tuple[list[_Section], list[dict[str, Any]], str | None]:
        sizes: Counter[float] = Counter()
        for r in raw:
            sizes[r.size] += len(r.text)
        body = sizes.most_common(1)[0][0]
        # The title: the leading page-1 blocks in a font size no later block uses.
        top = raw[0].size
        n_title = next((i for i, r in enumerate(raw) if r.size != top), len(raw))
        if top <= body + 1 or raw[0].page != 1 or any(r.size >= top for r in raw[n_title:]):
            n_title = 0

        sections: list[_Section] = []
        blocks: list[dict[str, Any]] = []
        title_parts: list[str] = []
        current: _Section | None = None
        after_refs = False
        per_page: Counter[int] = Counter()
        used: set[str] = set()

        for i, r in enumerate(raw):
            per_page[r.page] += 1
            block_id = f"b_{r.page}_{per_page[r.page]}"
            kind, label = "paragraph", None

            if i < n_title:
                title_parts.append(r.text)
                kind = "other"
            elif _is_heading(r, body):
                number, heading = split_number(r.text, allow_letters=after_refs)
                level = level_of(number)
                parent = next((s for s in reversed(sections) if s.level < level), None)
                role = role_of(heading)
                if after_refs and role is None and (number is None or number[0].isalpha()):
                    role = "appendix"
                role = role or (parent.role if parent else "other")
                after_refs = after_refs or role == "references"
                sid = "sec_" + (number.lower().replace(".", "_") if number else slug(heading))
                while sid in used:
                    sid += "_x"
                used.add(sid)
                current = _Section(sid, heading, number, level, parent.id if parent else None, role)
                sections.append(current)
                kind = "heading"
            elif m := _CAPTION.match(r.text):
                kind, label = "caption", f"{'Table' if m.group(1) == 'Table' else 'Figure'} {m.group(2)}"
            elif current is None:
                kind = "other"  # front matter: authors, affiliations
            elif r.mono or (r.n_lines <= 2 and "=" in r.text and _EQ_NUMBER.search(r.text)):
                kind = "equation"
                if m := _EQ_NUMBER.search(r.text):
                    label = f"Eq. ({m.group(1)})"
            elif current and current.role == "references":
                kind = "reference"

            # Heading blocks are the section's title, not its content.
            if current and kind != "heading":
                current.block_ids.append(block_id)
            x0, y0, x1, y1 = r.bbox
            blocks.append(
                {
                    "id": block_id,
                    "kind": kind,
                    "text": normalize(r.text),
                    "section_id": current.id if current else None,
                    "page": r.page,
                    "bbox": {"page": r.page, "x0": x0, "y0": y0, "x1": x1, "y1": y1},
                    "label": label,
                }
            )
        return sections, blocks, " ".join(title_parts) or None
