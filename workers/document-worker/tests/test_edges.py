"""P3-08: E8 edge extraction and post-processing (scripted provider, no network)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from test_stages import DOC, PASSAGES, Scripted, nodes

from methodgraph_worker.extraction.edges import RAW_FILE, calls, extract_edges
from methodgraph_worker.extraction.verify import NOT_FOUND_NOTE, Verifier

VERIFIER = Verifier(DOC, PASSAGES)
STAGE = {**nodes()[0], "id": "stage_retrieval", "type": "stage", "name": "Retrieval", "evidence": []}


def graph_nodes() -> list[dict[str, Any]]:
    ns = [{**n, "parent_id": None} for n in nodes()]
    for n in ns:
        if n["id"] in ("comp_bm25", "comp_dense_encoder", "comp_faiss_index", "algo_score_fusion"):
            n["parent_id"] = "stage_retrieval"
    return [{**STAGE, "parent_id": None}, *ns]


def edge(source: str, target: str, quote: str, type_: str = "data_flow", **kw: Any) -> dict[str, Any]:
    e = {
        "source": source,
        "target": target,
        "type": type_,
        "label": "",
        "stated": "explicit",
        "reason": None,
        "evidence": [{"passage_id": "P5", "quote": quote}],
    }
    return e | kw


FAISS = "passage vectors are indexed with FAISS"


def run(tmp_path: Path, *responses: dict[str, Any], max_nodes: int = 100) -> tuple[Any, Scripted]:
    provider = Scripted(*(json.dumps(r) for r in responses))
    result = extract_edges(provider, graph_nodes(), PASSAGES, VERIFIER, "HyRe", tmp_path, max_nodes)
    return result, provider


def answer(*edges: dict[str, Any], missing: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"edges": list(edges), "missing_components": missing or []}


def test_unknown_ids_dropped_and_logged(tmp_path: Path) -> None:
    result, _ = run(
        tmp_path,
        answer(edge("comp_dense_encoder", "comp_faiss_index", FAISS), edge("comp_ghost", "comp_faiss_index", FAISS)),
    )
    assert [(e["source"], e["target"]) for e in result.edges] == [("comp_dense_encoder", "comp_faiss_index")]
    assert result.dropped == [
        {"source": "comp_ghost", "target": "comp_faiss_index", "type": "data_flow", "why": "unknown id"}
    ]


def test_parent_child_and_self_loop_edges_dropped(tmp_path: Path) -> None:
    result, _ = run(
        tmp_path,
        answer(
            edge("comp_bm25", "stage_retrieval", FAISS),
            edge("stage_retrieval", "comp_faiss_index", FAISS),
            edge("comp_bm25", "comp_bm25", FAISS),
        ),
    )
    assert result.edges == []
    assert [d["why"] for d in result.dropped] == [
        "between a node and its parent",
        "between a node and its parent",
        "self-loop",
    ]


def test_duplicates_merged(tmp_path: Path) -> None:
    second = {"passage_id": "P5", "quote": "For dense retrieval we use a bi-encoder"}
    result, _ = run(
        tmp_path,
        answer(
            edge("comp_dense_encoder", "comp_faiss_index", FAISS, stated="inferred", reason="vectors go to the index"),
            edge("comp_dense_encoder", "comp_faiss_index", FAISS, label="passage vectors"),
            edge("comp_dense_encoder", "comp_faiss_index", FAISS, evidence=[second]),
            edge("comp_dense_encoder", "comp_faiss_index", FAISS, type_="sequence"),
        ),
    )
    assert [(e["id"], e["type"]) for e in result.edges] == [("e_01", "data_flow"), ("e_02", "sequence")]
    merged = result.edges[0]
    assert (merged["label"], merged["stated"], merged["user_note"]) == ("passage vectors", "explicit", None)
    assert [x["quote"] for x in merged["evidence"]] == [FAISS, second["quote"]]
    assert all(x["verification"] == "exact" for x in merged["evidence"])


def test_inferred_edges_keep_the_reason(tmp_path: Path) -> None:
    reason = "Both retrievers' scores are fused, so BM25 output reaches the fusion step."
    result, _ = run(
        tmp_path,
        answer(
            edge("comp_bm25", "algo_score_fusion", "s(q, d) = lambda * s_bm25(q, d)", stated="inferred", reason=reason)
        ),
    )
    assert (result.edges[0]["stated"], result.edges[0]["user_note"]) == ("inferred", reason)


def test_inferred_without_reason_is_repaired(tmp_path: Path) -> None:
    bad = answer(edge("comp_dense_encoder", "comp_faiss_index", FAISS, stated="inferred", reason=" "))
    good = answer(edge("comp_dense_encoder", "comp_faiss_index", FAISS))
    result, provider = run(tmp_path, bad, good)
    assert provider.requests[1].prompt_id == "extract_edges+repair_json"
    assert "an inferred edge needs a non-empty reason" in provider.requests[1].user
    assert result.repairs == 1 and len(result.edges) == 1
    log = json.loads((tmp_path / RAW_FILE).read_text())
    assert [x["attempt"] for x in log] == ["initial", "repair"]


def test_unverified_explicit_edge_demoted(tmp_path: Path) -> None:
    result, _ = run(tmp_path, answer(edge("comp_bm25", "comp_faiss_index", "BM25 results are written to FAISS")))
    e = result.edges[0]
    assert (e["stated"], e["user_note"], e["evidence"][0]["verification"]) == ("inferred", NOT_FOUND_NOTE, "failed")
    assert result.demoted == ["e_01"] and result.quotes == {"exact": 0, "fuzzy": 0, "failed": 1}


def test_missing_components_recorded_not_added(tmp_path: Path) -> None:
    gap = {"name": "Pyserini", "passage_id": "P5", "quote": "default Pyserini parameters"}
    result, _ = run(tmp_path, answer(missing=[gap, {**gap, "name": "pyserini"}]))
    assert result.missing_components == [gap]
    assert result.edges == []


def test_prompt_lists_nodes_and_their_passages(tmp_path: Path) -> None:
    _, provider = run(tmp_path, answer())
    user = provider.requests[0].user
    assert "comp_bm25 | component | BM25 sparse retriever | stage_retrieval" in user
    assert "dataset_wikipedia | dataset | Wikipedia corpus | -" in user
    assert "[P5]" in user and "[P4]" in user, "evidence passages plus the overview caption"
    assert "[P1]" not in user and "[P14]" not in user


def test_large_graphs_are_called_per_stage(tmp_path: Path) -> None:
    ns = graph_nodes()
    plan = calls(ns, max_nodes=10)
    assert [b for b, _ in plan] == ["edges:stage_retrieval", "edges:stages"]
    shown = {n["id"] for n in plan[0][1]}
    assert {"comp_bm25", "stage_retrieval", "dataset_wikipedia"} <= shown, "children + top-level nodes"
    assert [n["id"] for n in plan[1][1]] == ["stage_retrieval"]
    assert calls(ns) == [("edges", ns)]
    result, provider = run(
        tmp_path,
        answer(edge("comp_dense_encoder", "comp_faiss_index", FAISS)),
        answer(edge("comp_dense_encoder", "comp_faiss_index", FAISS)),
        max_nodes=10,
    )
    assert len(provider.requests) == 2 and len(result.edges) == 1, "duplicates across calls are merged"
