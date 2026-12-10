"""PDF → NormalizedDocument parsers (extraction-pipeline.md E2)."""

from methodgraph_worker.parsers.base import Parser, dump
from methodgraph_worker.parsers.pymupdf_parser import PyMuPDFParser

__all__ = ["Parser", "PyMuPDFParser", "dump"]
