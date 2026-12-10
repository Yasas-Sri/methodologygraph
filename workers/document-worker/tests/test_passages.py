"""P3-03: E3 passage selection, batching and formatting."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

import pytest

from methodgraph_worker.extraction.passages import batch, save, select, words
from methodgraph_worker.models.generated.document import Document

REPO = Path(__file__).resolve().parents[3]
HYRE = json.loads((REPO / "fixtures/papers/hyre-sample/normalized-document.json").read_text())
SNAPSHOT = Path(__file__).parent / "snapshots" / "hyre_passages.txt"


def doc(data: dict[str, Any] = HYRE) -> Document:
    return Document.model_validate(data)


def test_hyre_selection() -> None:
    d = doc()
    roles = {s.id.root: s.role.value for s in d.sections}
    chosen = {p.block_id for p in select(d)}
    for b in d.blocks:
        if roles[b.section_id.root if b.section_id else ""] in {"method", "experiments"}:
            assert b.id.root in chosen, b.id.root
    assert "b_1_1" in chosen, "the 'Our contribution' intro block"
    assert "b_abs_1" in chosen, "the abstract"


def test_hyre_batches_and_snapshot() -> None:
    d = doc()
    passages = select(d)
    assert [p.id for p in passages] == [f"P{i}" for i in range(1, len(passages) + 1)]
    batches = batch(d, passages)
    assert [p for b in batches for p in b.passages] == passages, "reading order, nothing lost"
    text = "\n\n=====\n\n".join(f"{b.id}\n{b.format()}" for b in batches) + "\n"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        SNAPSHOT.write_text(text)
    assert text == SNAPSHOT.read_text(), "run with UPDATE_SNAPSHOTS=1 to accept a deliberate change"


def with_blocks(extra_sections: list[dict[str, Any]], blocks: list[dict[str, Any]]) -> Document:
    data = copy.deepcopy(HYRE)
    data["sections"] += extra_sections
    for b in blocks:
        b.setdefault("kind", "paragraph")
        b.setdefault("page", 3)
        b.setdefault("bbox", None)
        next(s for s in data["sections"] if s["id"] == b["section_id"])["block_ids"].append(b["id"])
    data["blocks"] += blocks
    return doc(data)


def section(id: str, heading: str, role: str) -> dict[str, Any]:
    return {"id": id, "heading": heading, "number": None, "level": 1, "parent_id": None, "role": role, "block_ids": []}


def test_low_scores_and_unhelpful_sections_are_left_out() -> None:
    d = with_blocks(
        [section("sec_rw", "Related Work", "related_work"), section("sec_ref", "References", "references")],
        [
            {"id": "b_intro_2", "section_id": "sec_1", "text": "Retrieval has a long history."},
            {"id": "b_rw", "section_id": "sec_rw", "text": "Prior work trains a dense encoder on a dataset."},
            {"id": "b_ref", "section_id": "sec_ref", "text": "[1] A. Author. A training pipeline. 2020."},
            {"id": "b_head", "section_id": "sec_2", "kind": "heading", "text": "Method pipeline"},
        ],
    )
    chosen = {p.block_id for p in select(d)}
    assert chosen.isdisjoint({"b_intro_2", "b_rw", "b_ref", "b_head"})


def test_overview_figures_and_method_equations_are_kept() -> None:
    d = with_blocks(
        [section("sec_res", "Results", "results")],
        [
            {"id": "b_fig_9", "section_id": "sec_res", "kind": "caption", "text": "Figure 9: Overview of the system."},
            {"id": "b_tab_9", "section_id": "sec_res", "kind": "caption", "text": "Table 9: Overview of results."},
            {"id": "b_eq_9", "section_id": "sec_2_3", "kind": "equation", "text": "y = f(x)   (9)"},
        ],
    )
    chosen = {p.block_id for p in select(d)}
    assert "b_fig_9" in chosen and "b_eq_9" in chosen
    assert "b_tab_9" not in chosen, "only figure captions get the overview bonus"


def test_word_cap_drops_lowest_scores_first() -> None:
    d = doc()
    full = select(d)
    total = sum(words(p.text) for p in full)
    capped = select(d, max_total_words=total - 1)
    dropped = {p.block_id for p in full} - {p.block_id for p in capped}
    # b_4_2 has the lowest score (experiments 2, no keyword); it alone frees enough words.
    assert dropped == {"b_4_2"}
    assert sum(words(p.text) for p in capped) <= total - 1
    assert [p.id for p in capped] == [f"P{i}" for i in range(1, len(capped) + 1)], "relabelled in order"


@pytest.mark.parametrize("cap", [40, 100, 300])
def test_batches_respect_the_word_cap(cap: int) -> None:
    d = doc()
    passages = select(d)
    for b in batch(d, passages, max_words_per_call=cap):
        n = sum(words(p.text) for p in b.passages)
        assert n <= cap or len(b.passages) == 1, f"{b.id}: {n} words; only a single oversized block may exceed"
        assert len({p.section.split("_")[1] for p in b.passages}) == 1, "one top-level section per batch"


def test_save_writes_the_spec_fields(tmp_path: Path) -> None:
    d = doc()
    passages = select(d)
    save(tmp_path / "passages.json", passages, batch(d, passages))
    data = json.loads((tmp_path / "passages.json").read_text())
    assert data["passages"][0] == {
        "id": "P1",
        "block_id": "b_abs_1",
        "section": "sec_abstract",
        "page": 1,
        "text": passages[0].text,
    }
    assert data["batches"][0] == {"id": "B1", "passage_ids": ["P1"]}
