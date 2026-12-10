"""Long-running protocol methods (architecture.md §5)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from methodgraph_worker.parsers import DoclingParser, Parser, PyMuPDFParser, dump
from methodgraph_worker.protocol import Handler, JobContext, WorkerError


class ParseParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pdf_path: Path
    output_path: Path
    parser: Literal["docling", "pymupdf"]
    document_id: str | None = Field(None, pattern=r"^[a-z][a-z0-9_]*$", max_length=80)


def _parser(name: str) -> Parser:
    return DoclingParser() if name == "docling" else PyMuPDFParser()


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def parse_document(params: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
    try:
        p = ParseParams.model_validate(params)
    except ValidationError as e:
        raise WorkerError("bad_request", f"Invalid parse_document params: {e.errors()[0]['msg']}") from e
    doc = _parser(p.parser).parse(
        p.pdf_path, lambda cur, total, msg: ctx.progress("parse", cur, total, msg), ctx.cancelled
    )
    data = dump(doc)
    if p.document_id:
        data["document_id"] = p.document_id
    write_json_atomic(p.output_path, data)
    return {"output_path": str(p.output_path), "warnings": len(doc.warnings)}


HANDLERS: dict[str, Handler] = {"parse_document": parse_document}
