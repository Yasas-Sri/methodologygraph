#!/usr/bin/env python3
"""Parse fixture papers with the worker's parser and summarize the result for INDEX.md.

usage (from the repo root):
  uv run --project workers/document-worker python scripts/fixtures/parse_check.py [--parser pymupdf] <slug>...

Prints pages, time, section outline (number, heading, role), block kinds and parser warnings.
Writes nothing.
"""

from __future__ import annotations

import argparse
import time
from collections import Counter
from pathlib import Path

from methodgraph_worker.parsers import DoclingParser, PyMuPDFParser

PAPERS = Path(__file__).resolve().parents[2] / "fixtures" / "papers"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parser", choices=["docling", "pymupdf"], default="docling")
    ap.add_argument("slugs", nargs="+")
    args = ap.parse_args()
    parser = DoclingParser() if args.parser == "docling" else PyMuPDFParser()
    missing = [s for s in args.slugs if not (PAPERS / s / "paper.pdf").is_file()]
    if missing:
        have = sorted(p.parent.name for p in PAPERS.glob("*/paper.pdf"))
        print(f"no paper.pdf for: {', '.join(missing)}")
        print(f"fixture papers: {', '.join(have)}")
        return 2
    failed = 0
    for slug in args.slugs:
        print(f"== {slug}")
        start = time.monotonic()
        try:
            doc = parser.parse(PAPERS / slug / "paper.pdf", lambda c, t, m: print(f"   {m}", end="\r"), lambda: False)
        except Exception as e:  # report and go on with the next paper
            failed += 1
            print(f"   FAILED: {getattr(e, 'code', type(e).__name__)}: {e}")
            continue
        print(f"   {doc.source.page_count} pages in {time.monotonic() - start:.0f} s; title: {doc.metadata.title}")
        for s in doc.sections:
            print(f"   {'  ' * (s.level - 1)}{s.number or '-'} {s.heading}  [{s.role.value}]")
        kinds = Counter(b.kind.value for b in doc.blocks)
        print("   blocks:", ", ".join(f"{k} {n}" for k, n in kinds.most_common()))
        for w in doc.warnings:
            print(f"   warning {w.code}: {w.message}" + (f" (page {w.page})" if w.page else ""))
        if not doc.warnings:
            print("   no warnings")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
