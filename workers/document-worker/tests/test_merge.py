from typing import Any

from methodgraph_worker.extraction.merge import merge, normalize


def cand(name: str, type_: str = "component", **kw: Any) -> dict[str, Any]:
    c: dict[str, Any] = {
        "local_id": "n1",
        "name": name,
        "aliases": [],
        "type": type_,
        "description": f"About {name}.",
        "contribution": "unknown",
        "reused_from": None,
        "phase": "unknown",
        "inputs": [],
        "outputs": [],
        "attributes": [],
        "notation": [],
        "missing": [],
        "stated": "explicit",
        "evidence": [{"passage_id": "P1", "quote": f"we use {name}"}],
        "batch_id": "B1",
    }
    return {**c, **kw}


def attr(key: str, value: str | float, passage: str = "P1") -> dict[str, Any]:
    return {"key": key, "value": value, "unit": None, "passage_id": passage, "quote": f"{key} is {value}"}


def test_normalize() -> None:
    assert normalize("  The proposed   Listwise-Reranker (ours). ") == "listwise reranker ours"
    assert normalize("Our BM25") == "bm25"


def test_exact_name_merge_unions_evidence() -> None:
    a = cand("BM25", evidence=[{"passage_id": "P1", "quote": "BM25"}], phase="inference")
    b = cand("the bm25", evidence=[{"passage_id": "P4", "quote": "bm25 top-100"}], batch_id="B2")
    r = merge([a, b])
    assert len(r.nodes) == 1
    n = r.nodes[0]
    assert n["id"] == "comp_bm25"
    assert n["name"] == "BM25"
    assert n["phase"] == "inference"
    assert [e["passage_id"] for e in n["evidence"]] == ["P1", "P4"]
    assert r.possible_duplicates == []


def test_alias_merge() -> None:
    a = cand("Listwise cross-encoder reranker", "model", aliases=["the reranker"])
    b = cand("Reranker", "model", aliases=["listwise reranker"])
    r = merge([a, b])
    assert len(r.nodes) == 1
    assert r.nodes[0]["name"] == "Listwise cross-encoder reranker"
    assert set(r.nodes[0]["aliases"]) == {"the reranker", "Reranker", "listwise reranker"}


def test_hyphen_and_spacing_variants_merge() -> None:
    r = merge([cand("Cross-encoder", "model"), cand("cross encoder", "model"), cand("CrossEncoder", "model")])
    assert len(r.nodes) == 1
    assert r.nodes[0]["aliases"] == ["cross encoder", "CrossEncoder"]
    assert len(merge([cand("Re-ranker"), cand("x", aliases=["reranker"])]).nodes) == 1


def test_no_merge_across_types() -> None:
    r = merge([cand("BM25", "component"), cand("BM25", "baseline")])
    assert sorted(n["id"] for n in r.nodes) == ["baseline_bm25", "comp_bm25"]


def test_fuzzy_near_names_kept_separate_and_listed() -> None:
    r = merge([cand("Dense retriever"), cand("Dense passage retriever")])
    assert len(r.nodes) == 2
    assert r.possible_duplicates == [["comp_dense_retriever", "comp_dense_passage_retriever"]]


def test_unrelated_names_not_listed() -> None:
    r = merge([cand("BM25"), cand("FAISS index")])
    assert r.possible_duplicates == []


def test_attributes_dedupe_and_conflicts() -> None:
    a = cand("AdamW", "optimizer", attributes=[attr("learning_rate", "2e-5"), attr("batch_size", 32)])
    b = cand("AdamW", "optimizer", attributes=[attr("learning_rate", "2e-5", "P7"), attr("batch_size", 64)])
    n = merge([a, b]).nodes[0]
    assert [(x["key"], x["value"]) for x in n["attributes"]] == [
        ("learning_rate", "2e-5"),
        ("batch_size", 32),
        ("batch_size", 64),
    ]
    # the repeated learning rate keeps both quotes, so E7 can verify either one
    assert [e["passage_id"] for e in n["attributes"][0]["evidence"]] == ["P1", "P7"]
    assert "quote" not in n["attributes"][0]
    assert n["missing"] == [{"field": "batch_size", "note": "conflicting values reported"}]


def test_union_of_notation_missing_and_stated() -> None:
    note = {"symbol": r"\tau", "meaning": "temperature", "passage_id": "P2", "quote": "tau is the temperature"}
    gap = {"field": "warmup", "note": "not stated"}
    a = cand("Loss", "objective", notation=[note], missing=[gap], stated="inferred")
    b = cand("loss", "objective", notation=[note], missing=[gap], stated="explicit")
    n = merge([a, b]).nodes[0]
    assert n["notation"] == [
        {
            "symbol": r"\tau",
            "meaning": "temperature",
            "evidence": [{"passage_id": "P2", "quote": "tau is the temperature"}],
        }
    ]
    assert n["missing"] == [gap]
    assert n["stated"] == "explicit"


def test_known_values_win_over_unknown() -> None:
    a = cand("BM25", contribution="unknown")
    b = cand("BM25", contribution="reused", reused_from="[12]")
    n = merge([a, b]).nodes[0]
    assert (n["contribution"], n["reused_from"]) == ("reused", "[12]")


def test_ids_use_type_prefix_and_are_deduplicated() -> None:
    r = merge(
        [cand("Score fusion", "algorithm"), cand("Score-fusion!", "other"), cand("Passage split", "preprocessing")]
    )
    assert [n["id"] for n in r.nodes] == ["algo_score_fusion", "other_score_fusion", "prep_passage_split"]
    # distinct names whose ASCII slug is the same get a suffix
    assert [n["id"] for n in merge([cand("\u03b1-encoder"), cand("\u03b2-encoder")]).nodes] == [
        "comp_encoder",
        "comp_encoder_2",
    ]
    assert merge([cand("\u03c4")]).nodes[0]["id"] == "comp_node"
