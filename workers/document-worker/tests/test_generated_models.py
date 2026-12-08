"""The generated pydantic models accept the fixtures and round-trip them unchanged."""

import json
from pathlib import Path

from methodgraph_worker.models.generated.document import Document
from methodgraph_worker.models.generated.graph import Graph

ROOT = Path(__file__).resolve().parents[3]


def test_hyre_graph_round_trips() -> None:
    data = json.loads((ROOT / "fixtures/expected-graphs/hyre-sample.graph.json").read_text())
    graph = Graph.model_validate(data)
    assert len(graph.nodes) == 28
    assert graph.model_dump(mode="json", exclude_unset=True) == data


def test_hyre_document_round_trips() -> None:
    data = json.loads((ROOT / "fixtures/papers/hyre-sample/normalized-document.json").read_text())
    assert Document.model_validate(data).model_dump(mode="json", exclude_unset=True) == data
