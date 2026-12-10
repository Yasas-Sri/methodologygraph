"""P3-07: E7 evidence verification."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from methodgraph_worker.extraction.passages import select
from methodgraph_worker.extraction.verify import NOT_FOUND_NOTE, Verifier, match, verify_nodes
from methodgraph_worker.models.generated.document import Document

REPO = Path(__file__).resolve().parents[3]
HYRE = json.loads((REPO / "fixtures/papers/hyre-sample/normalized-document.json").read_text())
GRAPH = json.loads((REPO / "fixtures/expected-graphs/hyre-sample.graph.json").read_text())


def verifier(edits: dict[str, str] | None = None) -> Verifier:
    data = copy.deepcopy(HYRE)
    for b in data["blocks"]:
        b["text"] = (edits or {}).get(b["id"], b["text"])
    doc = Document.model_validate(data)
    return Verifier(doc, select(doc))


def block_text(v: Verifier, block_id: str) -> str:
    return v.blocks[block_id]


def ws(s: str) -> str:
    return " ".join(s.split())


def test_exact_offsets_select_the_quote() -> None:
    v = verifier()
    ev = v.verify({"passage_id": "P5", "quote": "For sparse retrieval we use\n  BM25"})
    assert ev["verification"] == "exact" and ev["block_id"] == "b_2_2_1" and ev["passage_id"] == "P5"
    assert ws(block_text(v, "b_2_2_1")[ev["char_start"] : ev["char_end"]]) == ws(ev["quote"])


def test_fuzzy_with_ligature_and_curly_quotes() -> None:
    text = "We ﬁne-tune the dense encoder on the “training” split and train the reranker."
    v = verifier({"b_3_1": text})
    ev = v.verify({"passage_id": "P10", "quote": 'We fine-tune the dense encoder on the "training" split'})
    assert ev["verification"] == "fuzzy", "matches only after normalization, so not V016-exact"
    assert text[ev["char_start"] : ev["char_end"]] == "We ﬁne-tune the dense encoder on the “training” split"


def test_fuzzy_with_line_break_hyphen() -> None:
    text = "Our listwise re-\nranker instead concatenates the question with a window of candidates."
    v = verifier({"b_2_3_1": text})
    ev = v.verify({"passage_id": "P8", "quote": "Our listwise reranker instead concatenates the question"})
    assert ev["verification"] == "fuzzy"
    assert text[ev["char_start"] : ev["char_end"]] == "Our listwise re-\nranker instead concatenates the question"
    short = v.verify({"passage_id": "P8", "quote": "reranker"})
    assert short["verification"] == "fuzzy", "a short quote across a line-break hyphen still matches"


def test_near_miss_is_fuzzy_unrelated_fails() -> None:
    v = verifier()
    near = v.verify({"passage_id": "P5", "quote": "For sparse retreival we use BM25 (Robertson and Zaragoza, 2009)"})
    assert near["verification"] == "fuzzy"
    assert v.verify({"passage_id": "P5", "quote": "We train for 3 epochs on 8 GPUs"})["verification"] == "failed"


def test_wrong_passage_id_found_in_sibling() -> None:
    v = verifier()
    ev = v.verify({"passage_id": "P5", "quote": "we min-max normalize each score"})
    assert (ev["verification"], ev["passage_id"], ev["block_id"]) == ("exact", "P6", "b_2_2_2")
    other_section = v.verify({"passage_id": "P5", "quote": "Our listwise reranker instead concatenates"})
    assert other_section["verification"] == "failed", "only the cited passage's section is searched"
    assert other_section["block_id"] == "b_2_2_1" and other_section["char_start"] is None


def test_unknown_passage_fails() -> None:
    ev = verifier().verify({"passage_id": "P99", "quote": "BM25"})
    assert (ev["verification"], ev["block_id"]) == ("failed", None)


def test_quote_longer_than_block_fails() -> None:
    assert match("BM25", "BM25 and a lot of other words") == ("failed", None, None)


def node(id_: str, stated: str, evidence: list[dict[str, Any]], attributes: list[dict[str, Any]]) -> dict[str, Any]:
    return {"id": id_, "stated": stated, "evidence": evidence, "attributes": attributes, "notation": []}


def test_failed_evidence_demotes_node_and_drops_attribute() -> None:
    good = {"passage_id": "P12", "quote": "The dense encoder uses a learning rate of 2e-5"}
    bad = {"passage_id": "P12", "quote": "a weight decay of 0.01"}
    nodes = [
        node(
            "optimizer_adamw",
            "explicit",
            [{"passage_id": "P12", "quote": "Both models are trained with SGD"}],
            [
                {"key": "learning_rate", "value": "2e-5", "unit": None, "evidence": [good]},
                {"key": "weight_decay", "value": "0.01", "unit": None, "evidence": [bad]},
            ],
        ),
        node("comp_bm25", "explicit", [{"passage_id": "P5", "quote": "we use BM25"}], []),
        node("stage_x", "inferred", [{"passage_id": "P5", "quote": "nowhere in the text"}], []),
    ]
    r = verify_nodes(nodes, verifier())
    adamw, bm25, stage = r.nodes
    assert (adamw["stated"], adamw["user_note"]) == ("inferred", NOT_FOUND_NOTE)
    assert adamw["evidence"][0]["verification"] == "failed", "failed evidence is kept for debugging"
    assert [a["key"] for a in adamw["attributes"]] == ["learning_rate"]
    assert adamw["attributes"][0]["evidence"][0]["verification"] == "exact"
    assert bm25["stated"] == "explicit" and "user_note" not in bm25
    assert stage["stated"] == "inferred" and "user_note" not in stage, "inferred items are not notes"
    assert r.demoted == ["optimizer_adamw"]
    assert r.dropped == [{"kind": "attribute", "node": "optimizer_adamw", "key": "weight_decay"}]
    assert r.quotes == {"exact": 2, "fuzzy": 0, "failed": 3}
    assert nodes[0]["stated"] == "explicit", "input is not mutated"


def test_every_exact_result_satisfies_v016() -> None:
    """All quotes of the HyRe expected graph, cited by their block's passage."""
    v = verifier()
    passage_of = {p.block_id: p.id for p in v.passages.values()}
    results = [
        v.verify({"passage_id": passage_of[e["block_id"]], "quote": e["quote"]})
        for e in GRAPH["evidence"]
        if e["block_id"] in passage_of
    ]
    assert len(results) > 20
    assert all(r["verification"] == "exact" for r in results)
    for r in results:
        assert ws(v.blocks[r["block_id"]][r["char_start"] : r["char_end"]]) == ws(r["quote"])
