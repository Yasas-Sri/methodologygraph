"""Builds sections and blocks from a parser's reading-order stream of items. Shared by every
parser so heading levels, roles, labels and ids follow the same rules (extraction-pipeline.md E2)."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from methodgraph_worker.parsers.text import level_of, normalize, role_of, slug, split_number

CAPTION = re.compile(r"^(Figure|Fig\.|Table)\s*(\d+)\s*[:.]")
EQ_NUMBER = re.compile(r"\((\d+)\)$")
_SUBFIGURE = re.compile(r"^\([a-z]\)\s")
# Subsections of these may take a more specific role from their own heading; others inherit.
_SPECIALIZABLE = {"method", "other", "appendix"}
_AFTER_BODY = {"experiments", "results", "discussion", "conclusion", "references", "appendix"}

# Hints a parser may give; the builder can still reclassify (e.g. a "heading" that is a caption).
Hint = (
    str  # title | heading | paragraph | equation | caption | table | figure | list_item | footnote | reference | other
)


@dataclass
class Section:
    id: str
    heading: str
    number: str | None
    level: int
    parent_id: str | None
    role: str
    block_ids: list[str] = field(default_factory=list)


def looks_like_equation(text: str, n_lines: int = 1) -> bool:
    return n_lines <= 2 and "=" in text and EQ_NUMBER.search(text) is not None and len(text) < 300


class Builder:
    def __init__(self) -> None:
        self.sections: list[Section] = []
        self.blocks: list[dict[str, Any]] = []
        self.title_parts: list[str] = []
        self._current: Section | None = None
        self._after_refs = False
        self._per_page: Counter[int] = Counter()
        self._used: set[str] = set()

    def add(self, hint: Hint, text: str, page: int, bbox: tuple[float, float, float, float] | None) -> None:
        text = normalize(text)
        if not text and hint not in {"figure", "table"}:
            return
        self._per_page[page] += 1
        block_id = f"b_{page}_{self._per_page[page]}"
        kind, label = hint, None

        if hint == "title":
            self.title_parts.append(text)
            kind = "other"
        elif (m := CAPTION.match(text)) and hint in {"heading", "paragraph", "caption"}:
            kind, label = "caption", f"{'Table' if m.group(1) == 'Table' else 'Figure'} {m.group(2)}"
        elif hint == "heading":
            kind = self._heading(text, page)
        elif hint == "paragraph" and looks_like_equation(text):
            kind = "equation"
        elif self._current is None and hint == "paragraph":
            kind = "other"  # front matter: authors, affiliations
        elif self._current and self._current.role == "references" and hint == "paragraph":
            kind = "reference"
        if kind == "equation" and (m := EQ_NUMBER.search(text)):
            label = f"Eq. ({m.group(1)})"

        if self._current and kind != "heading":  # the heading block is the section's title, not content
            self._current.block_ids.append(block_id)
        self.blocks.append(
            {
                "id": block_id,
                "kind": kind,
                "text": text,
                "section_id": self._current.id if self._current else None,
                "page": page,
                "bbox": None if bbox is None else dict(zip(("x0", "y0", "x1", "y1"), bbox, strict=True), page=page),
                "label": label,
            }
        )

    def _heading(self, text: str, page: int) -> str:
        """Open a section for a real heading; returns the block kind. Parsers (Docling especially)
        also call front matter and text inside figures "headings", so:
        - before the first real section (numbered, Abstract or Introduction) a heading is front
          matter: the first on page 1 is the title, the rest (authors, "Contents") are `other`;
        - in a numbered paper, an unnumbered heading without a role keyword, or a subfigure
          label "(a) ...", stays a heading block inside the current section."""
        number, heading = split_number(text, allow_letters=self._after_refs)
        keyword = role_of(heading)
        if not self.sections and number is None and keyword not in {"abstract", "introduction"}:
            if page == 1 and not self.title_parts:
                self.title_parts.append(text)
            return "other"
        numbered_paper = any(s.number for s in self.sections)
        if number is None and (_SUBFIGURE.match(text) or (numbered_paper and keyword is None)):
            return "heading"
        self._open_section(number, heading, keyword)
        return "heading"

    def _open_section(self, number: str | None, heading: str, keyword: str | None) -> None:
        level = level_of(number)
        parent = next((s for s in reversed(self.sections) if s.level < level), None)
        if parent and parent.role not in _SPECIALIZABLE:
            role = parent.role  # "2.2 Prior approaches" under Background stays related_work
        elif keyword:
            role = keyword
        elif self._after_refs:
            role = "appendix"  # "A Hyperparameters", "8 Open Source SAE Suite List"
        elif parent:
            role = parent.role
        elif number and self._in_body():
            role = "method"  # a top-level section between the introduction and the experiments
        else:
            role = "other"
        self._after_refs = self._after_refs or role == "references"
        sid = "sec_" + (number.lower().replace(".", "_") if number else slug(heading))
        while sid in self._used:
            sid += "_x"
        self._used.add(sid)
        self._current = Section(sid, heading, number, level, parent.id if parent else None, role)
        self.sections.append(self._current)

    def _in_body(self) -> bool:
        """After the introduction/background and before experiments, results and the end matter."""
        roles = {s.role for s in self.sections if s.level == 1}
        return bool(roles & {"introduction", "related_work"}) and not roles & _AFTER_BODY

    def document(
        self,
        *,
        sha256: str,
        filename: str,
        page_count: int,
        parser: dict[str, str],
        meta_title: str | None,
        authors: list[str],
        warnings: list[dict[str, Any]],
    ) -> dict[str, Any]:
        text_of = {b["id"]: b["text"] for b in self.blocks}
        abstract = next(
            (" ".join(text_of[i] for i in s.block_ids) for s in self.sections if s.role == "abstract"), None
        )
        return {
            "schema_version": "1.0",
            "document_id": f"doc_{sha256[:16]}",  # the parse handler sets the project's doc_<x>
            "source": {
                "kind": "pdf",
                "sha256": sha256,
                "filename": filename,
                "page_count": page_count,
                "text_extractable": True,
            },
            "parser": parser,
            "metadata": {
                "title": " ".join(self.title_parts) or meta_title or None,
                "authors": authors,
                "abstract": abstract or None,
            },
            "sections": [s.__dict__ for s in self.sections],
            "blocks": self.blocks,
            "warnings": warnings,
        }


def pdf_metadata(meta: dict[str, Any] | None) -> tuple[str | None, list[str]]:
    """Title and authors from the PDF's info dictionary."""
    meta = meta or {}
    title = (meta.get("title") or "").strip() or None
    authors = [a.strip() for a in re.split(r",|;|\band\b", meta.get("author") or "") if a.strip()]
    return title, authors
