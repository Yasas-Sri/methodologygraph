"""P3-06: E6 stage grouping. A scripted in-process provider stands in for the model (no network, rule 7)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from methodgraph_worker.extraction.passages import select
from methodgraph_worker.extraction.stages import RAW_FILE, check, fallback, group_stages
from methodgraph_worker.models.generated.document import Document
from methodgraph_worker.providers import LLMRequest, ProviderConfig

REPO = Path(__file__).resolve().parents[3]
DOC = Document.model_validate(json.loads((REPO / "fixtures/papers/hyre-sample/normalized-document.json").read_text()))
PASSAGES = select(DOC)

# HyRe's merged nodes (ids as in the expected graph) and the passage that first mentions each.
HYRE_NODES = [
    ("dataset_wikipedia", "dataset", "Wikipedia corpus", "inference", "P3"),
    ("prep_passage_split", "preprocessing", "Passage splitting", "inference", "P5"),
    ("comp_bm25", "component", "BM25 sparse retriever", "inference", "P5"),
    ("comp_dense_encoder", "model", "Dense bi-encoder", "both", "P5"),
    ("comp_faiss_index", "component", "FAISS passage index", "inference", "P5"),
    ("comp_score_norm", "preprocessing", "Min-max score normalization", "inference", "P6"),
    ("algo_score_fusion", "algorithm", "Score fusion", "inference", "P6"),
    ("model_reranker", "model", "Listwise cross-encoder reranker", "both", "P8"),
    ("algo_sliding_window", "algorithm", "Sliding-window score averaging", "inference", "P8"),
    ("model_reader", "model", "Fusion-in-Decoder reader", "inference", "P9"),
    ("output_answer", "output", "Short answer", "inference", "P9"),
    ("dataset_nq_train", "dataset", "Natural Questions (train split)", "training", "P10"),
    ("algo_hard_negatives", "algorithm", "BM25 hard-negative mining", "training", "P10"),
    ("training_dense", "training", "Dense encoder fine-tuning", "training", "P10"),
    ("training_reranker", "training", "Reranker training", "training", "P10"),
    ("objective_listwise", "objective", "Listwise softmax loss", "training", "P10"),
    ("optimizer_adamw", "optimizer", "AdamW", "training", "P12"),
    ("dataset_nq_test", "dataset", "Natural Questions (test set)", "unknown", "P13"),
    ("metric_recall", "metric", "Recall@20 / Recall@100", "unknown", "P13"),
    ("metric_em", "metric", "Exact match (EM)", "unknown", "P13"),
    ("baseline_bm25", "baseline", "BM25 alone", "unknown", "P13"),
]


def nodes() -> list[dict[str, Any]]:
    return [
        {
            "id": i,
            "name": name,
            "aliases": [],
            "type": t,
            "description": "",
            "contribution": "unknown",
            "reused_from": None,
            "phase": phase,
            "inputs": [],
            "outputs": [],
            "attributes": [],
            "notation": [],
            "missing": [],
            "stated": "explicit",
            "evidence": [{"passage_id": p, "quote": "x"}],
        }
        for i, t, name, phase, p in HYRE_NODES
    ]


def stage(name: str, members: list[str], passage: str, quote: str, phase: str = "inference") -> dict[str, Any]:
    return {
        "name": name,
        "description": f"The {name.lower()} step.",
        "contribution": "unknown",
        "phase": phase,
        "member_ids": members,
        "evidence": [{"passage_id": passage, "quote": quote}],
    }


VALID = {
    "stages": [
        stage(
            "Training",
            ["dataset_nq_train", "training_dense", "objective_listwise"],
            "P10",
            "training split",
            "training",
        ),
        stage("Listwise reranking", ["model_reranker", "algo_sliding_window"], "P8", "Our listwise reranker"),
        stage("Hybrid retrieval", ["comp_bm25", "comp_dense_encoder", "algo_score_fusion"], "P3", "a hybrid retriever"),
    ],
    "top_level_ids": ["dataset_wikipedia", "output_answer"],
}


class Scripted:
    """Returns the given responses in order and keeps the requests."""

    config = ProviderConfig(kind="openai_compatible", base_url="http://127.0.0.1:1/v1", model="scripted")

    def __init__(self, *responses: str):
        self.responses, self.requests = list(responses), []

    def complete(self, req: LLMRequest) -> str:
        self.requests.append(req)
        return self.responses.pop(0)


def run(tmp_path: Path, *responses: str) -> tuple[Any, Scripted]:
    provider = Scripted(*responses)
    return group_stages(provider, nodes(), PASSAGES, DOC, "HyRe", tmp_path), provider


def by_id(ns: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {n["id"]: n for n in ns}


def test_valid_output_creates_stages_and_parents(tmp_path: Path) -> None:
    result, provider = run(tmp_path, json.dumps(VALID))
    assert len(provider.requests) == 1
    user = provider.requests[0].user
    assert "comp_bm25 | component | BM25 sparse retriever | inference | §2.2 Hybrid First-Stage Retrieval" in user
    assert "  §2.1 Overview" in user, "the outline is indented by level"
    assert "[P3]" in user and "[P4]" in user and "[P8]" not in user, "overview passages only"
    ns = by_id(result.nodes)
    assert [n["id"] for n in result.nodes if n["type"] == "stage"] == [
        "stage_training",
        "stage_listwise_reranking",
        "stage_hybrid_retrieval",
    ]
    assert ns["comp_bm25"]["parent_id"] == "stage_hybrid_retrieval"
    assert ns["objective_listwise"]["parent_id"] == "stage_training"
    assert ns["dataset_wikipedia"]["parent_id"] is None
    assert ns["optimizer_adamw"]["parent_id"] is None, "unassigned nodes stay top level"
    # explicit only when the cited passage names the stage; E7 still has to verify the quote
    assert ns["stage_training"]["stated"] == "explicit"
    assert ns["stage_listwise_reranking"]["stated"] == "inferred"
    assert ns["stage_hybrid_retrieval"]["evidence"] == [{"passage_id": "P3", "quote": "a hybrid retriever"}]
    assert (result.fallback, result.repairs) == (False, 0)
    assert json.loads((tmp_path / RAW_FILE).read_text())[0]["attempt"] == "initial"


def test_check_rules() -> None:
    ids = {"a", "b", "c"}
    ok = {"stages": [{"member_ids": ["a"]}, {"member_ids": ["b"]}], "top_level_ids": ["c"]}
    assert check(ok, ids) == []
    bad = {"stages": [{"member_ids": ["a", "x"]}, {"member_ids": ["a"]}], "top_level_ids": ["b", "b"]}
    assert check(bad, ids) == ["unknown component id 'x'", "'a' appears more than once", "'b' appears more than once"]


def test_invalid_then_repaired(tmp_path: Path) -> None:
    dup = json.loads(json.dumps(VALID))
    dup["stages"][1]["member_ids"].append("comp_bm25")
    result, provider = run(tmp_path, json.dumps(dup), json.dumps(VALID))
    assert provider.requests[1].prompt_id == "group_stages+repair_json"
    assert "'comp_bm25' appears more than once" in provider.requests[1].user
    assert (result.fallback, result.repairs) == (False, 1)
    assert by_id(result.nodes)["comp_bm25"]["parent_id"] == "stage_hybrid_retrieval"


def test_invalid_after_repair_falls_back(tmp_path: Path) -> None:
    two = {"stages": VALID["stages"][:2], "top_level_ids": []}
    unknown = json.loads(json.dumps(VALID))
    unknown["stages"][0]["member_ids"].append("comp_ghost")
    result, provider = run(tmp_path, json.dumps(two), json.dumps(unknown))
    assert len(provider.requests) == 2, "one repair, then the fallback (no third call)"
    assert (result.fallback, result.repairs) == (True, 1)
    assert result.failed == {"stage": "E6", "batch_id": "stages", "problems": ["unknown component id 'comp_ghost'"]}
    ns = by_id(result.nodes)
    assert [n["id"] for n in result.nodes if n["type"] == "stage"] == [
        "stage_hybrid_first_stage_retrieval",
        "stage_listwise_reranking",
        "stage_answer_generation",
        "stage_training",
    ]
    assert ns["stage_training"]["stated"] == "inferred" and ns["stage_training"]["evidence"] == []
    assert ns["optimizer_adamw"]["parent_id"] == "stage_training"
    assert ns["metric_em"]["parent_id"] is None


def test_fallback_on_hyre_groups_by_method_subsection() -> None:
    data = fallback(nodes(), PASSAGES, DOC)
    assert [(s["name"], s["phase"], s["member_ids"]) for s in data["stages"]] == [
        (
            "Hybrid First-Stage Retrieval",
            "both",
            [
                "prep_passage_split",
                "comp_bm25",
                "comp_dense_encoder",
                "comp_faiss_index",
                "comp_score_norm",
                "algo_score_fusion",
            ],
        ),
        ("Listwise Reranking", "both", ["model_reranker", "algo_sliding_window"]),
        ("Answer Generation", "inference", ["model_reader", "output_answer"]),
        (
            "Training",
            "training",
            [
                "dataset_nq_train",
                "algo_hard_negatives",
                "training_dense",
                "training_reranker",
                "objective_listwise",
                "optimizer_adamw",
            ],
        ),
    ]
    # §2.1 Overview has one node and §4 Experiments isn't a method section: those stay top level
    assert all(s["evidence"] == [] and s["contribution"] == "unknown" for s in data["stages"])
    assert data["top_level_ids"] == []
