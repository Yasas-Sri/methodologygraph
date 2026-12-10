"""E6: group the merged nodes into 3–6 stages (extraction-pipeline.md E6), with a deterministic
fallback by method subsection when the model's answer stays invalid."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from methodgraph_worker.extraction.llm import RawLog, call
from methodgraph_worker.extraction.merge import new_id, normalize
from methodgraph_worker.extraction.passages import OVERVIEW_FIGURE, Passage, format_passage
from methodgraph_worker.models.generated.document import Document
from methodgraph_worker.prompts import load
from methodgraph_worker.providers import Provider

RAW_FILE = "stages.raw.json"
BATCH_ID = "stages"


@dataclass
class StageResult:
    nodes: list[dict[str, Any]] = field(default_factory=list)  # stage nodes first, then the input nodes with parent_id
    repairs: int = 0
    fallback: bool = False
    failed: dict[str, Any] | None = None  # for run.json failed_batches


def check(data: dict[str, Any], ids: set[str]) -> list[str]:
    """Rules the schema can't express: members exist and no id is used twice."""
    used = [i for s in data["stages"] for i in s["member_ids"]] + data["top_level_ids"]
    unknown = [f"unknown component id '{i}'" for i in dict.fromkeys(used) if i not in ids]
    counts = Counter(used)
    return unknown + [f"'{i}' appears more than once" for i, n in counts.items() if n > 1]


def _first_passage(node: dict[str, Any], passages: dict[str, Passage]) -> Passage | None:
    return next((passages[e["passage_id"]] for e in node["evidence"] if e["passage_id"] in passages), None)


def _outline(doc: Document) -> str:
    return "\n".join(
        "  " * (s.level - 1) + (f"§{s.number} {s.heading}" if s.number else f"§{s.heading}") for s in doc.sections
    )


def _overview(passages: list[Passage], doc: Document) -> list[Passage]:
    """The first method section that has passages, plus overview/pipeline figure captions."""
    method = [s.id.root for s in doc.sections if s.role.value == "method"]
    first = next((sid for sid in method if any(p.section == sid for p in passages)), None)
    return [p for p in passages if p.section == first or OVERVIEW_FIGURE.match(p.text)]


def fallback(nodes: list[dict[str, Any]], passages: list[Passage], doc: Document) -> dict[str, Any]:
    """One stage per method section/subsection that first mentions ≥ 2 nodes, in the model's answer shape."""
    by_id = {p.id: p for p in passages}
    groups: dict[str, list[dict[str, Any]]] = {}
    for n in nodes:
        p = _first_passage(n, by_id)
        if p is not None:
            groups.setdefault(p.section, []).append(n)
    stages = []
    for s in doc.sections:
        members = groups.get(s.id.root, [])
        if s.role.value != "method" or len(members) < 2:
            continue
        phases = {m["phase"] for m in members} - {"unknown"}
        phase = phases.pop() if len(phases) == 1 else ("both" if phases else "unknown")
        label = f"§{s.number} {s.heading}" if s.number else f"§{s.heading}"
        stages.append(
            {
                "name": s.heading,
                "description": f"Components described in {label}.",
                "contribution": "unknown",
                "phase": phase,
                "member_ids": [m["id"] for m in members],
                "evidence": [],
            }
        )
    return {"stages": stages, "top_level_ids": []}


def _apply(data: dict[str, Any], nodes: list[dict[str, Any]], passages: list[Passage]) -> list[dict[str, Any]]:
    by_id = {p.id: p for p in passages}
    used = {n["id"] for n in nodes}
    parent: dict[str, str] = {}
    stage_nodes = []
    for s in data["stages"]:
        sid = new_id("stage", s["name"], used)
        parent |= dict.fromkeys(s["member_ids"], sid)
        names_it = any(
            e["passage_id"] in by_id and normalize(s["name"]) in normalize(by_id[e["passage_id"]].text)
            for e in s["evidence"]
        )
        stage_nodes.append(
            {
                "id": sid,
                "name": s["name"],
                "aliases": [],
                "type": "stage",
                "description": s["description"],
                "contribution": s["contribution"],
                "reused_from": None,
                "phase": s["phase"],
                "inputs": [],
                "outputs": [],
                "attributes": [],
                "notation": [],
                "missing": [],
                # explicit only when a cited passage names the stage; E7 demotes it if the quote doesn't verify
                "stated": "explicit" if names_it else "inferred",
                "evidence": list(s["evidence"]),
                "parent_id": None,
            }
        )
    return stage_nodes + [{**n, "parent_id": parent.get(n["id"])} for n in nodes]


def group_stages(
    provider: Provider,
    nodes: list[dict[str, Any]],
    passages: list[Passage],
    doc: Document,
    paper_title: str,
    run_dir: Path,
) -> StageResult:
    by_id = {p.id: p for p in passages}
    rows = []
    for n in nodes:
        p = _first_passage(n, by_id)
        rows.append(f"{n['id']} | {n['type']} | {n['name']} | {n['phase']} | {p.label if p else '-'}")
    req = load("group_stages").render(
        paper_title=paper_title,
        outline=_outline(doc),
        nodes="\n".join(rows),
        passages="\n\n".join(format_passage(p) for p in _overview(passages, doc)),
    )
    ids = {n["id"] for n in nodes}
    out = call(provider, req, BATCH_ID, RawLog(run_dir / RAW_FILE), lambda d: check(d, ids))
    result = StageResult(repairs=int(out.repaired))
    data = out.data
    if data is None:
        result.fallback = True
        result.failed = {"stage": "E6", "batch_id": BATCH_ID, "problems": out.problems[:10]}
        data = fallback(nodes, passages, doc)
    result.nodes = _apply(data, nodes, passages)
    return result
