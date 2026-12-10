"""parse_document: params, progress, the project's document id, atomic output."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from methodgraph_worker.handlers import parse_document
from methodgraph_worker.protocol import JobContext, WorkerError

ROOT = Path(__file__).resolve().parents[3]
PDF = ROOT / "fixtures/papers/hyre-sample/paper.pdf"


def run(params: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []
    return parse_document(params, JobContext("job_1", events.append)), events


def test_writes_a_schema_valid_document_with_the_project_id(tmp_path: Path) -> None:
    out = tmp_path / "document/normalized-document.json"
    result, events = run(
        {"pdf_path": str(PDF), "output_path": str(out), "parser": "pymupdf", "document_id": "doc_0123abcd"}
    )
    assert result == {"output_path": str(out), "warnings": 1}
    doc = json.loads(out.read_text())
    jsonschema.validate(doc, json.loads((ROOT / "schemas/document.schema.json").read_text()))
    assert doc["document_id"] == "doc_0123abcd"
    assert [e["message"] for e in events] == ["page 1/2", "page 2/2"]
    assert all(e["stage"] == "parse" for e in events)
    assert [p.name for p in out.parent.iterdir()] == [out.name], "no temp files left"


def test_default_document_id(tmp_path: Path) -> None:
    out = tmp_path / "d.json"
    run({"pdf_path": str(PDF), "output_path": str(out), "parser": "pymupdf"})
    assert json.loads(out.read_text())["document_id"].startswith("doc_")


@pytest.mark.parametrize(
    "params",
    [
        {"pdf_path": "a.pdf", "output_path": "b.json"},
        {"pdf_path": "a.pdf", "output_path": "b.json", "parser": "grobid"},
        {"pdf_path": "a.pdf", "output_path": "b.json", "parser": "pymupdf", "document_id": "Doc-1"},
        {"pdf_path": "a.pdf", "output_path": "b.json", "parser": "pymupdf", "extra": 1},
    ],
)
def test_bad_params(params: dict[str, Any]) -> None:
    with pytest.raises(WorkerError) as e:
        run(params)
    assert e.value.code == "bad_request"


def test_parser_errors_leave_no_output(tmp_path: Path) -> None:
    out = tmp_path / "d.json"
    with pytest.raises(WorkerError) as e:
        run({"pdf_path": str(tmp_path / "missing.pdf"), "output_path": str(out), "parser": "pymupdf"})
    assert e.value.code == "file_not_found"
    assert not out.exists()
