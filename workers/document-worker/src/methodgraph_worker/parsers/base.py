"""The parser interface (extraction-pipeline.md E2) and its errors."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from methodgraph_worker.models.generated.document import Document as NormalizedDocument
from methodgraph_worker.protocol import WorkerError

ProgressFn = Callable[[int, int, str], None]
CancelledFn = Callable[[], bool]


class Parser(Protocol):
    name: str
    version: str

    def parse(self, pdf_path: Path, on_progress: ProgressFn, cancelled: CancelledFn) -> NormalizedDocument: ...


def dump(doc: NormalizedDocument) -> dict[str, Any]:
    """JSON form for normalized-document.json: optional fields that were never set are left out
    (the schema allows `null` only where it says so)."""
    return doc.model_dump(mode="json", exclude_unset=True)


def pdf_encrypted() -> WorkerError:
    return WorkerError("pdf_encrypted", "The PDF is password-protected.", retryable=False)


def pdf_no_text() -> WorkerError:
    return WorkerError(
        "pdf_no_text", "No extractable text (image-only PDF). OCR is not supported yet.", retryable=False
    )


def file_not_found(path: Path) -> WorkerError:
    return WorkerError("file_not_found", f"No such file: {path.name}", retryable=False)


def parser_failed(why: str) -> WorkerError:
    return WorkerError("parser_failed", f"Could not read the PDF: {why}", retryable=False)
