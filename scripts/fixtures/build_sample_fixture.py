"""Build the HyRe sample fixture: PDF + normalized document, then enrich the
hand-authored expected graph's evidence (page, section, offsets, bbox,
verification) from the normalized document.

Usage (from repo root):
    python scripts/fixtures/build_sample_fixture.py [slug]    # default: hyre-sample

`slug` names fixtures/papers/<slug>/paper.source.json and fixtures/expected-graphs/<slug>.graph.json.

Requires: reportlab, pymupdf. Output is deterministic (reportlab invariant mode).
This script doubles as a reference implementation of evidence verification
(see docs/extraction-pipeline.md, stage E7).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pymupdf
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[2]


def normalize_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- PDF
def build_pdf(src: dict, out: Path) -> None:
    styles = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=styles["Title"], fontSize=15, leading=19, alignment=TA_CENTER)
    authors = ParagraphStyle("a", parent=styles["Normal"], alignment=TA_CENTER, spaceAfter=10)
    h1 = ParagraphStyle("h1", parent=styles["Heading2"], fontSize=12, spaceBefore=8, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=styles["Heading3"], fontSize=10.5, spaceBefore=6, spaceAfter=3)
    body = ParagraphStyle("b", parent=styles["Normal"], fontSize=10, leading=13.5, spaceAfter=6)
    eq = ParagraphStyle("e", parent=body, fontName="Courier", fontSize=9, alignment=TA_CENTER, spaceBefore=4, spaceAfter=8)
    cap = ParagraphStyle("c", parent=body, fontName="Helvetica-Oblique", fontSize=9, leading=12)

    flow = [Paragraph(src["title"], title), Paragraph(", ".join(src["authors"]), authors)]
    for sec in src["sections"]:
        heading = f'{sec["number"]} {sec["heading"]}' if sec["number"] else sec["heading"]
        flow.append(Paragraph(heading, h1 if sec["level"] == 1 else h2))
        for b in sec["blocks"]:
            style = {"equation": eq, "caption": cap}.get(b["kind"], body)
            flow.append(Paragraph(b["text"].replace("&", "&amp;").replace("<", "&lt;"), style))
        flow.append(Spacer(1, 2))
    doc = SimpleDocTemplate(str(out), pagesize=LETTER, title=src["title"], author=", ".join(src["authors"]),
                            leftMargin=72, rightMargin=72, topMargin=72, bottomMargin=72, invariant=1)
    doc.build(flow)


# ---------------------------------------------------------------- locate blocks
def locate(pdf: pymupdf.Document, text: str) -> tuple[int | None, dict | None]:
    """Find page and bbox for a block: the PDF text block that holds its first words."""
    head = " ".join(normalize_ws(text).split(" ")[:6])
    for pno in range(pdf.page_count):
        page = pdf[pno]
        starts = page.search_for(head)
        if not starts:
            continue
        hit = pymupdf.Rect(starts[0])
        for x0, y0, x1, y1, *_ in page.get_text("blocks"):
            r = pymupdf.Rect(x0, y0, x1, y1)
            if r.intersects(hit):
                return pno + 1, {"page": pno + 1, "x0": round(r.x0, 2), "y0": round(r.y0, 2),
                                 "x1": round(r.x1, 2), "y1": round(r.y1, 2)}
    return None, None


def build_document(src: dict, pdf_path: Path, doc_id: str) -> dict:
    sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    pdf = pymupdf.open(pdf_path)
    sections, blocks, warnings = [], [], []
    for sec in src["sections"]:
        sections.append({
            "id": sec["id"], "heading": sec["heading"], "number": sec["number"], "level": sec["level"],
            "parent_id": sec.get("parent"), "role": sec["role"], "block_ids": [b["id"] for b in sec["blocks"]],
        })
        for b in sec["blocks"]:
            page, bbox = locate(pdf, b["text"])
            if page is None:
                warnings.append({"code": "block_not_located", "message": f'could not locate {b["id"]} in PDF', "page": None})
            blocks.append({
                "id": b["id"], "kind": b["kind"], "text": b["text"], "latex": None,
                "section_id": sec["id"], "page": page, "bbox": bbox, "label": b.get("label"),
            })
    return {
        "schema_version": "1.0",
        "document_id": doc_id,
        "source": {"kind": "pdf", "sha256": sha, "filename": "paper.pdf",
                   "page_count": pdf.page_count, "text_extractable": True},
        "parser": {"name": "fixture-builder", "version": "1.0"},
        "metadata": {"title": src["title"], "authors": src["authors"],
                     "abstract": src["sections"][0]["blocks"][0]["text"], "year": src["year"],
                     "arxiv_id": None, "doi": None},
        "sections": sections,
        "blocks": blocks,
        "warnings": warnings,
    }


# ---------------------------------------------------------------- evidence verification
def verify_quote(block_text: str, quote: str) -> tuple[str, int | None, int | None]:
    """Return (verification, char_start, char_end) of quote inside block_text.

    exact  = found after whitespace normalisation (offsets map to normalized text,
             which equals block.text for fixtures; real impl must map back).
    fuzzy  = best window similarity >= 0.9 (difflib), offsets of that window.
    failed = otherwise.
    """
    nb, nq = normalize_ws(block_text), normalize_ws(quote)
    i = nb.find(nq)
    if i >= 0:
        return "exact", i, i + len(nq)
    import difflib
    best, best_i = 0.0, None
    for start in range(0, max(1, len(nb) - len(nq) + 1)):
        ratio = difflib.SequenceMatcher(None, nb[start:start + len(nq)], nq).ratio()
        if ratio > best:
            best, best_i = ratio, start
    if best >= 0.9 and best_i is not None:
        return "fuzzy", best_i, best_i + len(nq)
    return "failed", None, None


def enrich_graph(doc: dict, graph_path: Path) -> list[str]:
    graph = json.loads(graph_path.read_text())
    by_block = {b["id"]: b for b in doc["blocks"]}
    sec_by_id = {s["id"]: s for s in doc["sections"]}
    problems = []
    for ev in graph["evidence"]:
        if ev["block_id"] is None:
            continue
        blk = by_block.get(ev["block_id"])
        if blk is None:
            problems.append(f'{ev["id"]}: unknown block {ev["block_id"]}')
            continue
        ver, s, e = verify_quote(blk["text"], ev["quote"])
        sec = sec_by_id.get(blk["section_id"])
        ev.update({
            "verification": ver, "char_start": s, "char_end": e, "page": blk["page"], "bbox": blk["bbox"],
            "section": (f'{sec["number"]} {sec["heading"]}' if sec and sec["number"] else (sec or {}).get("heading")),
        })
        if ver == "failed":
            problems.append(f'{ev["id"]}: quote not found in {ev["block_id"]}')
    graph["paper"]["source_sha256"] = doc["source"]["sha256"]
    graph_path.write_text(json.dumps(graph, indent=2, ensure_ascii=False) + "\n")
    return problems


def main() -> int:
    # --keep-pdf: re-derive the document and evidence from the committed PDF (reportlab output
    # differs between versions, and a new PDF changes the sha256 everything refers to).
    keep_pdf = "--keep-pdf" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--keep-pdf"]
    slug = args[0] if args else "hyre-sample"
    fix = ROOT / "fixtures" / "papers" / slug
    graph = ROOT / "fixtures" / "expected-graphs" / f"{slug}.graph.json"
    src = json.loads((fix / "paper.source.json").read_text())
    pdf_path = fix / "paper.pdf"
    if not keep_pdf:
        build_pdf(src, pdf_path)
    doc = build_document(src, pdf_path, "doc_" + slug.replace("-", "_"))
    (fix / "normalized-document.json").write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    print(f'pdf: {doc["source"]["page_count"]} pages, {len(doc["blocks"])} blocks, {len(doc["warnings"])} warnings')
    problems = enrich_graph(doc, graph)
    for p in problems:
        print("PROBLEM:", p)
    return 1 if problems or doc["warnings"] else 0


if __name__ == "__main__":
    sys.exit(main())
