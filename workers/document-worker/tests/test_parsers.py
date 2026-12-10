"""P2-03: parser interface, text helpers and the PyMuPDF parser."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pymupdf
import pytest
from rapidfuzz import fuzz

from methodgraph_worker.parsers import DoclingParser, Parser, PyMuPDFParser, dump
from methodgraph_worker.parsers.text import join_lines, normalize, role_of, split_number
from methodgraph_worker.protocol import Cancelled, WorkerError

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "fixtures/papers/hyre-sample"


def parse(path: Path, parser: Parser | None = None) -> dict:
    progress: list[tuple[int, int, str]] = []
    doc = (parser or PyMuPDFParser()).parse(path, lambda c, t, m: progress.append((c, t, m)), lambda: False)
    assert progress and progress[-1][0] == progress[-1][1]
    return dump(doc)


def iou(a: dict, b: dict) -> float:
    ix = max(0.0, min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]))
    iy = max(0.0, min(a["y1"], b["y1"]) - max(a["y0"], b["y0"]))
    area = lambda r: (r["x1"] - r["x0"]) * (r["y1"] - r["y0"])  # noqa: E731
    inter = ix * iy
    return inter / (area(a) + area(b) - inter)


PARSERS = [
    pytest.param(PyMuPDFParser, id="pymupdf"),
    pytest.param(DoclingParser, id="docling", marks=pytest.mark.slow),
]


@pytest.mark.parametrize("parser", PARSERS)
def test_hyre_sample_matches_the_fixture_document(parser: type[Parser]) -> None:
    doc = parse(FIXTURE / "paper.pdf", parser())
    schema = json.loads((ROOT / "schemas/document.schema.json").read_text())
    jsonschema.validate(doc, schema)

    expected = json.loads((FIXTURE / "normalized-document.json").read_text())
    assert len(expected["blocks"]) == 14
    for want in expected["blocks"]:
        best = max(doc["blocks"], key=lambda b: fuzz.partial_ratio(want["text"], b["text"]))
        assert fuzz.partial_ratio(want["text"], best["text"]) >= 90, want["id"]
        assert best["page"] == want["page"], want["id"]
        assert best["kind"] == want["kind"], want["id"]
        assert iou(best["bbox"], want["bbox"]) >= 0.5, (want["id"], best["bbox"], want["bbox"])

    sections = {s["heading"]: s for s in doc["sections"]}
    for heading in ["Overview", "Hybrid First-Stage Retrieval", "Listwise Reranking", "Answer Generation"]:
        assert sections[heading]["role"] == "method"
        assert sections[heading]["level"] == 2
        assert sections[heading]["parent_id"] == sections["Method"]["id"]
    assert sections["Hybrid First-Stage Retrieval"]["number"] == "2.2"
    assert sections["Abstract"]["role"] == "abstract"
    assert sections["Introduction"]["role"] == "introduction"
    assert sections["Experiments"]["role"] == "experiments"
    assert doc["metadata"]["title"].startswith("HyRe: Hybrid Sparse-Dense Retrieval")
    assert doc["metadata"]["abstract"].startswith("We present HyRe")
    labels = {b["label"] for b in doc["blocks"] if b["label"]}
    assert labels == {"Figure 1", "Eq. (1)", "Eq. (2)"}
    ids = {b["id"] for b in doc["blocks"]}
    assert all(i in ids for s in doc["sections"] for i in s["block_ids"])


def test_pymupdf_warns_that_it_is_the_fallback() -> None:
    assert [w["code"] for w in parse(FIXTURE / "paper.pdf")["warnings"]] == ["fallback_parser"]


@pytest.mark.slow
def test_docling_errors(tmp_path: Path) -> None:
    doc = pymupdf.open()
    doc.new_page().draw_rect(pymupdf.Rect(50, 50, 200, 200), fill=(0, 0, 0))
    doc.save(tmp_path / "img.pdf")
    with pytest.raises(WorkerError) as e:
        parse(tmp_path / "img.pdf", DoclingParser())
    assert e.value.code == "pdf_no_text"
    with pytest.raises(WorkerError) as e:
        parse(tmp_path / "nope.pdf", DoclingParser())
    assert e.value.code == "file_not_found"
    with pytest.raises(Cancelled):
        DoclingParser().parse(FIXTURE / "paper.pdf", lambda *a: None, lambda: True)


@pytest.mark.parametrize("parser", PARSERS)
def test_parsing_is_deterministic(parser: type[Parser]) -> None:
    assert parse(FIXTURE / "paper.pdf", parser()) == parse(FIXTURE / "paper.pdf", parser())


def _pdf(tmp_path: Path, pages: list[list[tuple[str, float, str]]], **save: object) -> Path:
    """A PDF with (text, size, font) lines per page."""
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page()
        y = 72.0
        for text, size, font in lines:
            page.insert_text((72, y), text, fontsize=size, fontname=font)
            y += size * 2.2
    path = tmp_path / "t.pdf"
    doc.save(path, **save)  # type: ignore[arg-type]
    return path


def test_encrypted_pdf(tmp_path: Path) -> None:
    path = _pdf(
        tmp_path, [[("Secret", 11, "helv")]], encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="o"
    )
    with pytest.raises(WorkerError) as e:
        parse(path)
    assert e.value.code == "pdf_encrypted"


def test_image_only_pdf(tmp_path: Path) -> None:
    doc = pymupdf.open()
    doc.new_page().draw_rect(pymupdf.Rect(50, 50, 200, 200), fill=(0, 0, 0))
    doc.save(tmp_path / "img.pdf")
    with pytest.raises(WorkerError) as e:
        parse(tmp_path / "img.pdf")
    assert e.value.code == "pdf_no_text"


def test_broken_pdf(tmp_path: Path) -> None:
    (tmp_path / "bad.pdf").write_bytes(b"%PDF-1.4 not really")
    with pytest.raises(WorkerError) as e:
        parse(tmp_path / "bad.pdf")
    assert e.value.code in {"parser_failed", "pdf_no_text"}


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(WorkerError) as e:
        parse(tmp_path / "nope.pdf")
    assert e.value.code == "file_not_found"


def test_cancel(tmp_path: Path) -> None:
    with pytest.raises(Cancelled):
        PyMuPDFParser().parse(FIXTURE / "paper.pdf", lambda *a: None, lambda: True)


def test_references_and_appendix(tmp_path: Path) -> None:
    body = "This is ordinary body text that runs long enough to be a paragraph of the paper."
    path = _pdf(
        tmp_path,
        [
            [
                ("1 Our Approach", 12, "hebo"),
                (body, 10, "helv"),
                ("References", 12, "hebo"),
                ("Smith, J. A paper. 2020.", 10, "helv"),
                ("A Hyperparameters", 12, "hebo"),
                (body, 10, "helv"),
                ("A.1 Optimizer", 11, "hebo"),
                (body, 10, "helv"),
            ]
        ],
    )
    doc = parse(path)
    sections = {s["heading"]: s for s in doc["sections"]}
    assert sections["Our Approach"]["role"] == "method"
    assert sections["References"]["role"] == "references"
    assert sections["Hyperparameters"] == {**sections["Hyperparameters"], "number": "A", "role": "appendix", "level": 1}
    assert sections["Optimizer"]["parent_id"] == sections["Hyperparameters"]["id"]
    assert sections["Optimizer"]["role"] == "appendix"
    ref = next(b for b in doc["blocks"] if b["text"].startswith("Smith"))
    assert ref["kind"] == "reference"


def test_normalize_and_join_lines() -> None:
    assert normalize("the  ﬁrst\tﬂow ") == "the first flow"
    assert join_lines(["a retrieval pipe-", "line that", "", "uses Sparse-", "Dense scores"]) == (
        "a retrieval pipeline that uses Sparse- Dense scores"
    )


def test_heading_numbers_and_roles() -> None:
    assert split_number("2.2 Hybrid Retrieval", allow_letters=False) == ("2.2", "Hybrid Retrieval")
    assert split_number("3. Training", allow_letters=False) == ("3", "Training")
    assert split_number("A Simple Baseline", allow_letters=False) == (None, "A Simple Baseline")
    assert split_number("B.2 Datasets", allow_letters=True) == ("B.2", "Datasets")
    assert role_of("Implementation Details") == "experiments"
    assert role_of("Training Details") == "experiments"
    assert role_of("Model Architecture") == "method"
    assert role_of("Related Work") == "related_work"
    assert role_of("Ablation Study") == "results"
    assert role_of("Fine-Tuning") == "method"
    assert role_of("Pre-training Objective") == "method"
    assert role_of("Listwise Reranking") is None


def _outline(items: list[tuple[str, str]]) -> list[tuple[str | None, str, str]]:
    """Feed (hint, text) items on page 1 through the Builder; return (number, heading, role)."""
    from methodgraph_worker.parsers.structure import Builder

    b = Builder()
    for hint, text in items:
        b.add(hint, text, 1, None)
    return [(s.number, s.heading, s.role) for s in b.sections]


def test_front_matter_headings_are_not_sections() -> None:
    from methodgraph_worker.parsers.structure import Builder

    b = Builder()
    for hint, text in [
        ("heading", "Cross-Model KV Cache Transfer: A Closed-Form Linear Mapping"),  # has "Model"
        ("heading", "Ada Example Ben Sample"),
        ("heading", "Contents"),
        ("heading", "Abstract"),
        ("paragraph", "We map caches."),
    ]:
        b.add(hint, text, 1, None)
    assert b.title_parts == ["Cross-Model KV Cache Transfer: A Closed-Form Linear Mapping"]
    assert [s.heading for s in b.sections] == ["Abstract"]
    assert [blk["kind"] for blk in b.blocks] == ["other", "other", "other", "heading", "paragraph"]


def test_figure_text_called_heading_stays_in_its_section() -> None:
    outline = _outline(
        [
            ("heading", "1 Introduction"),
            ("heading", "2 Method"),
            ("heading", "(a) Unbounded loop: context tax compounds"),
            ("heading", "Isolation"),
            ("heading", "2.1 Details"),
            ("heading", "Acknowledgments"),
            ("heading", "References"),
        ]
    )
    assert [h for _, h, _ in outline] == ["Introduction", "Method", "Details", "Acknowledgments", "References"]
    assert outline[3] == (None, "Acknowledgments", "other")


def test_unnamed_body_sections_are_method_and_subsections_inherit() -> None:
    outline = _outline(
        [
            ("heading", "1 Introduction"),
            ("heading", "1.3 Harness and Model, Tuned Together"),
            ("heading", "2 Background and Related Work"),
            ("heading", "2.2 Prior approaches"),
            ("heading", "3 Mapper design"),
            ("heading", "3.1 Per-head ridge regression"),
            ("heading", "3.2 Training details"),
            ("heading", "4 Experiments"),
            ("heading", "4.2 Main results"),
            ("heading", "5 Leftovers"),
            ("heading", "References"),
            ("heading", "8 Open Source SAE Suite List"),
        ]
    )
    roles = {h: r for _, h, r in outline}
    assert roles == {
        "Introduction": "introduction",
        "Harness and Model, Tuned Together": "introduction",
        "Background and Related Work": "related_work",
        "Prior approaches": "related_work",
        "Mapper design": "method",
        "Per-head ridge regression": "method",
        "Training details": "experiments",
        "Experiments": "experiments",
        "Main results": "experiments",
        "Leftovers": "other",
        "References": "references",
        "Open Source SAE Suite List": "appendix",
    }
