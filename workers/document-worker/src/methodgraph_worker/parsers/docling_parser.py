"""Main parser: Docling layout items mapped to blocks (extraction-pipeline.md E2, ADR 0004).
The first run downloads Docling's layout and table models from Hugging Face (README)."""

from __future__ import annotations

import hashlib
from functools import cache
from importlib.metadata import version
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
from methodgraph_worker.parsers.structure import Builder, pdf_metadata
from methodgraph_worker.parsers.text import role_of, split_number
from methodgraph_worker.protocol import Cancelled

# Docling label → block hint; labels not listed (page headers/footers, form fields) are dropped.
_HINTS = {
    "title": "title",
    "section_header": "heading",
    "text": "paragraph",
    "paragraph": "paragraph",
    "caption": "caption",
    "formula": "equation",
    "table": "table",
    "picture": "figure",
    "chart": "figure",
    "list_item": "list_item",
    "footnote": "footnote",
    "reference": "reference",
    "code": "other",
}


@cache
def _converter() -> Any:
    """Built once per worker: loading the models takes seconds."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import LayoutObjectDetectionOptions, PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    # Egret-medium separates adjacent paragraphs and display equations that Heron (the default) merges.
    options = PdfPipelineOptions(
        do_ocr=False,  # no OCR in the MVP; image-only PDFs fail with pdf_no_text
        layout_options=LayoutObjectDetectionOptions.from_preset("layout_egret_medium"),
    )
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    converter.initialize_pipeline(InputFormat.PDF)
    return converter


class DoclingParser:
    name = "docling"
    version = f"0.1+docling{version('docling')}"

    def parse(self, pdf_path: Path, on_progress: ProgressFn, cancelled: CancelledFn) -> NormalizedDocument:
        try:
            data = pdf_path.read_bytes()
            pdf = pymupdf.open(stream=data, filetype="pdf")
        except FileNotFoundError as e:
            raise file_not_found(pdf_path) from e
        except Exception as e:
            raise parser_failed(str(e)) from e
        if pdf.needs_pass:
            raise pdf_encrypted()

        converter = _converter()
        b = Builder()
        warnings: list[dict[str, Any]] = []
        # One page per call, for progress and cancellation; sections span pages in the Builder.
        for pno in range(1, pdf.page_count + 1):
            if cancelled():
                raise Cancelled()
            try:
                result = converter.convert(pdf_path, page_range=(pno, pno), raises_on_error=False)
            except Exception as e:
                raise parser_failed(str(e)) from e
            if result.status.value not in {"success", "partial_success"}:
                warnings.append({"code": "page_failed", "message": f"Docling could not read page {pno}.", "page": pno})
            else:
                self._add_page(b, result.document)
            on_progress(pno, pdf.page_count, f"page {pno}/{pdf.page_count}")
        if not any(blk["text"] for blk in b.blocks):
            raise pdf_no_text()

        meta_title, authors = pdf_metadata(pdf.metadata)
        return NormalizedDocument.model_validate(
            b.document(
                sha256=hashlib.sha256(data).hexdigest(),
                filename=pdf_path.name,
                page_count=pdf.page_count,
                parser={"name": self.name, "version": self.version},
                meta_title=meta_title,
                authors=authors,
                warnings=warnings,
            )
        )

    @staticmethod
    def _add_page(b: Builder, doc: Any) -> None:
        for item, _level in doc.iterate_items():
            hint = _HINTS.get(item.label.value)
            if hint is None or not item.prov:
                continue
            prov = item.prov[0]
            if hint == "table":
                text = item.export_to_markdown(doc=doc)
            elif hint == "equation":
                text = item.text or item.orig  # .text is filled only by formula enrichment
            else:
                text = getattr(item, "text", "")
            # Docling sometimes calls the paper title a section header: the first, unnumbered,
            # keyword-less header before anything else is the title.
            if hint == "heading" and not b.blocks and split_number(text, allow_letters=False)[0] is None:
                if role_of(text) is None:
                    hint = "title"
            bb = prov.bbox.to_top_left_origin(doc.pages[prov.page_no].size.height)
            b.add(hint, text, prov.page_no, (bb.l, bb.t, bb.r, bb.b))
