"""P3-04: E4 node extraction through the replay provider (no network, rule 7).

Responses are hand-written until P3-09 records real ones; they are keyed exactly as the real
provider's would be, so the same code path runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from methodgraph_worker.cache import write_entry
from methodgraph_worker.extraction.llm import InvalidResponse, parse_json, repair_request, validated
from methodgraph_worker.extraction.nodes import RAW_FILE, extract_nodes
from methodgraph_worker.extraction.passages import Batch, batch, select
from methodgraph_worker.models.generated.document import Document
from methodgraph_worker.prompts import load
from methodgraph_worker.protocol import WorkerError
from methodgraph_worker.providers import LLMRequest, ProviderConfig, cache_key, make_provider

REPO = Path(__file__).resolve().parents[3]
DOC = Document.model_validate(json.loads((REPO / "fixtures/papers/hyre-sample/normalized-document.json").read_text()))
TITLE = DOC.metadata.title or ""
BATCHES = batch(DOC, select(DOC))
RECORDED = ProviderConfig(kind="openai_compatible", base_url="http://127.0.0.1:8080/v1", model="replay-hand-written")
EMPTY = '{"candidates": []}'


def bm25(**over: Any) -> dict[str, Any]:
    c = {
        "local_id": "c1",
        "name": "BM25",
        "aliases": [],
        "type": "algorithm",
        "description": "Sparse retriever used for first-stage retrieval.",
        "contribution": "reused",
        "reused_from": "Robertson and Zaragoza, 2009",
        "phase": "inference",
        "inputs": ["question"],
        "outputs": ["ranked passages"],
        "attributes": [],
        "notation": [],
        "missing": [],
        "stated": "explicit",
        "evidence": [{"passage_id": "P5", "quote": "For sparse retrieval we use BM25 (Robertson and Zaragoza, 2009)"}],
    }
    return c | over


METHOD_ANSWER = json.dumps(
    {
        "candidates": [
            bm25(),
            bm25(
                local_id="c2",
                name="listwise reranker",
                type="model",
                description="Cross-encoder that scores a window of 20 candidates jointly.",
                contribution="novel",
                reused_from=None,
                attributes=[
                    {
                        "key": "window_size",
                        "value": 20,
                        "unit": "passages",
                        "passage_id": "P8",
                        "quote": "a window of 20 candidate passages",
                    }
                ],
                evidence=[{"passage_id": "P8", "quote": "Our listwise reranker instead concatenates the question"}],
            ),
        ]
    }
)


class Counting:
    def __init__(self, inner: Any):
        self.inner, self.config, self.requests = inner, inner.config, []

    def complete(self, req: LLMRequest) -> str:
        self.requests.append(req)
        return self.inner.complete(req)


def request(b: Batch) -> LLMRequest:
    return load("extract_nodes").render(paper_title=TITLE, passages=b.format())


def replay(tmp_path: Path, answers: dict[str, str], repairs: dict[str, tuple[str, str]] | None = None) -> Counting:
    """`answers`: batch id → first response (default empty). `repairs`: batch id → (invalid first
    response, repair response)."""
    d = tmp_path / "replay"
    d.mkdir()
    (d / "provider.json").write_text(RECORDED.model_dump_json())
    for b in BATCHES:
        req = request(b)
        first = answers.get(b.id, EMPTY)
        if repairs and b.id in repairs:
            first, fixed = repairs[b.id]
            try:
                validated(first, req.schema or {})
                found: list[str] = []
            except InvalidResponse as e:
                found = e.problems
            rep = repair_request(req, first, found)
            write_entry(d, cache_key(RECORDED, rep), rep, fixed)
        write_entry(d, cache_key(RECORDED, req), req, first)
    cfg = ProviderConfig(kind="replay", base_url="replay://", model="replay", replay_dir=str(d))
    return Counting(make_provider(cfg))


def test_hyre_replay_produces_candidates(tmp_path: Path) -> None:
    provider = replay(tmp_path, {"B3": METHOD_ANSWER})
    progress: list[tuple[int, int]] = []
    result = extract_nodes(provider, BATCHES, TITLE, tmp_path, lambda c, t, _m: progress.append((c, t)))
    assert [(c["name"], c["batch_id"]) for c in result.candidates] == [("BM25", "B3"), ("listwise reranker", "B3")]
    assert result.candidates[1]["attributes"][0]["value"] == 20
    assert (result.repairs, result.failed_batches) == (0, [])
    assert len(provider.requests) == len(BATCHES), "one call per batch"
    assert progress[0] == (0, len(BATCHES)) and progress[-1] == (len(BATCHES), len(BATCHES))
    log = json.loads((tmp_path / RAW_FILE).read_text())
    assert [(e["batch_id"], e["attempt"]) for e in log] == [(b.id, "initial") for b in BATCHES]


def test_invalid_response_triggers_exactly_one_repair(tmp_path: Path) -> None:
    broken = json.dumps({"candidates": [bm25(type="retriever", evidence=[])]})
    provider = replay(tmp_path, {}, {"B3": (broken, METHOD_ANSWER)})
    result = extract_nodes(provider, BATCHES, TITLE, tmp_path)
    assert len(provider.requests) == len(BATCHES) + 1, "exactly one extra call"
    fix = provider.requests[3]
    assert fix.prompt_id == "extract_nodes+repair_json"
    assert "'retriever' is not one of" in fix.user and "should be non-empty" in fix.user
    assert broken in fix.user, "the previous response is shown"
    assert (result.repairs, result.failed_batches) == (1, [])
    assert [c["name"] for c in result.candidates] == ["BM25", "listwise reranker"]
    log = json.loads((tmp_path / RAW_FILE).read_text())
    assert [(e["batch_id"], e["attempt"]) for e in log if e["batch_id"] == "B3"] == [
        ("B3", "initial"),
        ("B3", "repair"),
    ]


def test_still_invalid_after_repair_fails_the_batch_and_the_run_continues(tmp_path: Path) -> None:
    provider = replay(tmp_path, {"B4": METHOD_ANSWER}, {"B3": ("Sorry, I can't.", "still not JSON")})
    result = extract_nodes(provider, BATCHES, TITLE, tmp_path)
    assert len(provider.requests) == len(BATCHES) + 1
    assert result.failed_batches == [{"stage": "E4", "batch_id": "B3", "problems": ["the response is not JSON"]}]
    assert {c["batch_id"] for c in result.candidates} == {"B4"}, "later batches still ran"


def test_provider_errors_end_the_run(tmp_path: Path) -> None:
    d = tmp_path / "empty"
    d.mkdir()
    (d / "provider.json").write_text(RECORDED.model_dump_json())
    provider = make_provider(ProviderConfig(kind="replay", base_url="replay://", model="r", replay_dir=str(d)))
    with pytest.raises(WorkerError, match="No replay response"):
        extract_nodes(provider, BATCHES, TITLE, tmp_path)


def test_cancel_between_batches(tmp_path: Path) -> None:
    provider = replay(tmp_path, {})
    calls = iter([False, True])
    with pytest.raises(WorkerError) as e:
        extract_nodes(provider, BATCHES, TITLE, tmp_path, cancelled=lambda: next(calls))
    assert e.value.code == "cancelled"
    assert len(provider.requests) == 1


@pytest.mark.parametrize(
    "text",
    [
        EMPTY,
        f"```json\n{EMPTY}\n```",
        f"Here is the JSON:\n{EMPTY}\nHope this helps.",
    ],
)
def test_parse_json_takes_the_json_out(text: str) -> None:
    assert parse_json(text) == {"candidates": []}


def test_repair_prompt_keeps_paper_text_in_the_passages_slot() -> None:
    req = request(BATCHES[2])
    rep = repair_request(req, "{bad", ["$: not JSON"] * 12)
    assert rep.user.startswith(req.user) and rep.system == req.system and rep.schema == req.schema
    assert "… and 2 more" in rep.user
