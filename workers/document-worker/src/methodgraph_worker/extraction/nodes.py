"""E4: node candidates, one `extract_nodes` call per passage batch (extraction-pipeline.md E4)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from methodgraph_worker.extraction.llm import RawLog, call
from methodgraph_worker.extraction.passages import Batch
from methodgraph_worker.prompts import load
from methodgraph_worker.protocol import Cancelled
from methodgraph_worker.providers import Provider

RAW_FILE = "nodes.raw.json"


@dataclass
class NodeResult:
    candidates: list[dict[str, Any]] = field(default_factory=list)  # each with its `batch_id`
    repairs: int = 0
    failed_batches: list[dict[str, Any]] = field(default_factory=list)  # for run.json


def extract_nodes(
    provider: Provider,
    batches: list[Batch],
    paper_title: str,
    run_dir: Path,
    on_progress: Callable[[int, int, str], None] = lambda _c, _t, _m: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> NodeResult:
    prompt = load("extract_nodes")
    log = RawLog(run_dir / RAW_FILE)
    result = NodeResult()
    for i, batch in enumerate(batches, 1):
        if cancelled():
            raise Cancelled()
        on_progress(i - 1, len(batches), f"Extracting components: batch {i} of {len(batches)}")
        req = prompt.render(paper_title=paper_title, passages=batch.format())
        out = call(provider, req, batch.id, log)
        result.repairs += out.repaired
        if out.data is None:
            result.failed_batches.append({"stage": "E4", "batch_id": batch.id, "problems": out.problems[:10]})
            continue
        result.candidates += [{**c, "batch_id": batch.id} for c in out.data["candidates"]]
    on_progress(len(batches), len(batches), "Components extracted")
    return result
