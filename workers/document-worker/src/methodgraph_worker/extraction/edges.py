"""E8: edges between the merged nodes (extraction-pipeline.md E8): model calls, then
deterministic post-processing and quote verification (E7)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from methodgraph_worker.extraction.llm import RawLog, call
from methodgraph_worker.extraction.passages import OVERVIEW_FIGURE, Passage, format_passage
from methodgraph_worker.extraction.verify import NOT_FOUND_NOTE, Verifier
from methodgraph_worker.prompts import load
from methodgraph_worker.protocol import Cancelled
from methodgraph_worker.providers import Provider

RAW_FILE = "edges.raw.json"
MAX_NODES_PER_CALL = 40


@dataclass
class EdgeResult:
    edges: list[dict[str, Any]] = field(default_factory=list)
    missing_components: list[dict[str, Any]] = field(default_factory=list)  # suggestions only, never added
    dropped: list[dict[str, Any]] = field(default_factory=list)  # {source, target, type, why}
    demoted: list[str] = field(default_factory=list)  # edge ids
    quotes: dict[str, int] = field(default_factory=dict)
    repairs: int = 0
    failed_batches: list[dict[str, Any]] = field(default_factory=list)


def check(data: dict[str, Any]) -> list[str]:
    """The conditional rule the schema can't express: inferred edges give a reason."""
    return [
        f"$.edges[{i}]: an inferred edge needs a non-empty reason"
        for i, e in enumerate(data["edges"])
        if e["stated"] == "inferred" and not (e["reason"] or "").strip()
    ]


def calls(nodes: list[dict[str, Any]], max_nodes: int = MAX_NODES_PER_CALL) -> list[tuple[str, list[dict[str, Any]]]]:
    """(batch id, nodes shown) per call: all nodes at once, or for large graphs one call per stage
    (its children + every top-level node) and one with only the stages, for stage-to-stage flow."""
    if len(nodes) <= max_nodes:
        return [("edges", nodes)]
    top = [n for n in nodes if n["parent_id"] is None]
    stages = [n for n in nodes if n["type"] == "stage"]
    out = [(f"edges:{s['id']}", [n for n in nodes if n["parent_id"] == s["id"]] + top) for s in stages]
    return [*out, ("edges:stages", stages)]


def _passages(shown: list[dict[str, Any]], passages: list[Passage]) -> list[Passage]:
    used = {e["passage_id"] for n in shown for e in n["evidence"]}
    return [p for p in passages if p.id in used or OVERVIEW_FIGURE.match(p.text)]


def postprocess(raw: list[dict[str, Any]], nodes: list[dict[str, Any]], verifier: Verifier, result: EdgeResult) -> None:
    parent = {n["id"]: n["parent_id"] for n in nodes}
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    for e in raw:
        s, t = e["source"], e["target"]
        why = (
            "unknown id"
            if s not in parent or t not in parent
            else "self-loop"
            if s == t
            else "between a node and its parent"
            if parent[s] == t or parent[t] == s
            else None
        )
        if why:
            result.dropped.append({"source": s, "target": t, "type": e["type"], "why": why})
            continue
        key = (s, t, e["type"])
        if key not in merged:
            merged[key] = {**e, "evidence": list(e["evidence"])}
            continue
        m = merged[key]
        m["evidence"] += [x for x in e["evidence"] if x not in m["evidence"]]
        m["label"] = m["label"] or e["label"]
        m["reason"] = m["reason"] or e["reason"]
        if e["stated"] == "explicit":
            m["stated"] = "explicit"

    counts: Counter[str] = Counter()
    for i, e in enumerate(merged.values(), 1):
        evidence = [verifier.verify(x) for x in e["evidence"]]
        counts.update(x["verification"] for x in evidence)
        edge = {
            "id": f"e_{i:02d}",
            "source": e["source"],
            "target": e["target"],
            "type": e["type"],
            "label": e["label"],
            "stated": e["stated"],
            "user_note": e["reason"] if e["stated"] == "inferred" else None,
            "evidence": evidence,
        }
        if edge["stated"] == "explicit" and not any(x["verification"] in ("exact", "fuzzy") for x in evidence):
            edge["stated"], edge["user_note"] = "inferred", NOT_FOUND_NOTE
            result.demoted.append(edge["id"])
        result.edges.append(edge)
    result.quotes = {k: counts[k] for k in ("exact", "fuzzy", "failed")}


def extract_edges(
    provider: Provider,
    nodes: list[dict[str, Any]],
    passages: list[Passage],
    verifier: Verifier,
    paper_title: str,
    run_dir: Path,
    max_nodes: int = MAX_NODES_PER_CALL,
    on_progress: Callable[[int, int, str], None] = lambda _c, _t, _m: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> EdgeResult:
    """`nodes` are E6/E7 output (with `parent_id`)."""
    prompt = load("extract_edges")
    log = RawLog(run_dir / RAW_FILE)
    result = EdgeResult()
    raw: list[dict[str, Any]] = []
    plan = calls(nodes, max_nodes)
    for i, (batch_id, shown) in enumerate(plan, 1):
        if cancelled():
            raise Cancelled()
        on_progress(i - 1, len(plan), f"Extracting connections: call {i} of {len(plan)}")
        rows = "\n".join(f"{n['id']} | {n['type']} | {n['name']} | {n['parent_id'] or '-'}" for n in shown)
        text = "\n\n".join(format_passage(p) for p in _passages(shown, passages))
        out = call(provider, prompt.render(paper_title=paper_title, nodes=rows, passages=text), batch_id, log, check)
        result.repairs += out.repaired
        if out.data is None:
            result.failed_batches.append({"stage": "E8", "batch_id": batch_id, "problems": out.problems[:10]})
            continue
        raw += out.data["edges"]
        for m in out.data["missing_components"]:
            if m["name"].lower() not in {x["name"].lower() for x in result.missing_components}:
                result.missing_components.append(m)
    postprocess(raw, nodes, verifier, result)
    on_progress(len(plan), len(plan), "Connections extracted")
    return result
