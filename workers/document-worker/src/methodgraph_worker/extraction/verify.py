"""E7: verify every quote against the document text (extraction-pipeline.md E7) and apply the
provenance rules of graph-schema.md §4.2. Deterministic, no LLM."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from methodgraph_worker.extraction.passages import Passage
from methodgraph_worker.models.generated.document import Document

FUZZY_THRESHOLD = 90
NOT_FOUND_NOTE = "evidence not found in text"
_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'", "‛": "'", "“": '"', "”": '"', "„": '"', "‟": '"'})
_LINE_BREAK_HYPHEN = re.compile(r"(?<=\w)- (?=[a-z])")


def normalize(text: str) -> tuple[str, list[int]]:
    """NFKC (ligatures), straight quotes, collapsed whitespace, line-break hyphens joined
    ("re- ranker" → "reranker"). Returns the text and, per character, its index in `text`."""
    chars: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKC", ch).translate(_QUOTES):
            if c.isspace():
                if not chars or chars[-1] == " ":
                    continue
                c = " "
            chars.append(c)
            index.append(i)
    if chars and chars[-1] == " ":
        chars.pop()
        index.pop()
    s = "".join(chars)
    gone = {j for m in _LINE_BREAK_HYPHEN.finditer(s) for j in (m.start(), m.start() + 1)}
    return "".join(c for j, c in enumerate(s) if j not in gone), [x for j, x in enumerate(index) if j not in gone]


def _ws(s: str) -> str:
    return " ".join(s.split())


def match(block: str, quote: str) -> tuple[str, int | None, int | None]:
    """(verification, char_start, char_end) of `quote` in `block`. `exact` only when the raw span
    equals the quote up to whitespace (V016); a match that needs more normalization is `fuzzy`."""
    nb, index = normalize(block)
    nq, _ = normalize(quote)
    if not nq or len(nq) > len(nb):
        return "failed", None, None
    i = nb.find(nq)
    if i >= 0:
        start, end = index[i], index[i + len(nq) - 1] + 1
        return ("exact" if _ws(block[start:end]) == _ws(quote) else "fuzzy"), start, end
    al = fuzz.partial_ratio_alignment(nq, nb, score_cutoff=FUZZY_THRESHOLD)
    if al is not None and al.dest_end > al.dest_start:
        return "fuzzy", index[al.dest_start], index[al.dest_end - 1] + 1
    return "failed", None, None


class Verifier:
    def __init__(self, doc: Document, passages: list[Passage]):
        self.blocks = {b.id.root: b.text for b in doc.blocks}
        self.passages = {p.id: p for p in passages}

    def verify(self, ev: dict[str, Any]) -> dict[str, Any]:
        """`ev` with `block_id`, `verification`, `char_start`, `char_end`. Tries the cited passage,
        then the other passages of its section (models sometimes cite the wrong id): first exact
        match wins, otherwise the first fuzzy one. `passage_id` becomes the passage that matched."""
        cited = self.passages.get(ev["passage_id"])
        failed = {**ev, "block_id": cited.block_id if cited else None, "verification": "failed"}
        failed |= {"char_start": None, "char_end": None}
        if cited is None:
            return failed
        siblings = [p for p in self.passages.values() if p.section == cited.section and p is not cited]
        fuzzy = None
        for p in [cited, *siblings]:
            verification, start, end = match(self.blocks[p.block_id], ev["quote"])
            found = {**ev, "passage_id": p.id, "block_id": p.block_id, "verification": verification}
            found |= {"char_start": start, "char_end": end}
            if verification == "exact":
                return found
            if verification == "fuzzy" and fuzzy is None:
                fuzzy = found
        return fuzzy or failed


@dataclass
class VerifyResult:
    nodes: list[dict[str, Any]]
    quotes: dict[str, int] = field(default_factory=dict)  # run.json quotes
    demoted: list[str] = field(default_factory=list)  # run.json demoted_to_inferred
    dropped: list[dict[str, Any]] = field(default_factory=list)  # run.json dropped


def _verified(evidence: list[dict[str, Any]]) -> bool:
    return any(e["verification"] in ("exact", "fuzzy") for e in evidence)


def verify_nodes(nodes: list[dict[str, Any]], verifier: Verifier) -> VerifyResult:
    """Verify node, attribute and notation quotes. An explicit node with no verified quote is
    demoted to inferred with a note; an attribute with no verified quote is dropped."""
    result = VerifyResult([])
    counts: Counter[str] = Counter()

    def check(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = [verifier.verify(e) for e in evidence]
        counts.update(e["verification"] for e in out)
        return out

    for n in nodes:
        node = {**n, "evidence": check(n["evidence"])}
        node["notation"] = [{**x, "evidence": check(x["evidence"])} for x in n["notation"]]
        node["attributes"] = []
        for a in n["attributes"]:
            a = {**a, "evidence": check(a["evidence"])}
            if _verified(a["evidence"]):
                node["attributes"].append(a)
            else:
                result.dropped.append({"kind": "attribute", "node": n["id"], "key": a["key"]})
        if node["stated"] == "explicit" and not _verified(node["evidence"]):
            node["stated"] = "inferred"
            node["user_note"] = NOT_FOUND_NOTE
            result.demoted.append(n["id"])
        result.nodes.append(node)
    result.quotes = {k: counts[k] for k in ("exact", "fuzzy", "failed")}
    return result
