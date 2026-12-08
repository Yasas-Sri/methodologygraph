"""Generate one invalid graph per semantic rule from the valid HyRe graph.

Each file tests/fixtures/invalid/<CODE>.graph.json must make the validator
report <CODE>: V-codes as errors, W-codes as warnings (W files have no errors). Both the Python reference and the Rust validator are tested
against this directory. Usage: python scripts/fixtures/build_invalid_fixtures.py
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from check_fixtures import semantic_check  # noqa: E402

base = json.loads((ROOT / "fixtures/expected-graphs/hyre-sample.graph.json").read_text())
doc = json.loads((ROOT / "fixtures/papers/hyre-sample/normalized-document.json").read_text())
OUT = ROOT / "tests/fixtures/invalid"


def mut(code, fn, use_doc=False):
    g = copy.deepcopy(base)
    fn(g)
    errs, warns = semantic_check(g, doc if use_doc else None)
    if code.startswith("W"):
        assert not errs, (code, errs)
        errs = warns
    assert any(e.startswith(code) for e in errs), (code, errs)
    (OUT / f"{code}.graph.json").write_text(json.dumps(g, indent=2) + "\n")
    print(code, "ok")


def n(g, i): return next(x for x in g["nodes"] if x["id"] == i)
def e(g, i): return next(x for x in g["edges"] if x["id"] == i)
def ev(g, i): return next(x for x in g["evidence"] if x["id"] == i)

mut("V001", lambda g: g["nodes"].append(copy.deepcopy(n(g, "comp_bm25"))))
mut("V002", lambda g: g["edges"].append(copy.deepcopy(e(g, "e_01"))))
mut("V003", lambda g: g["evidence"].append(copy.deepcopy(ev(g, "ev_01"))))
mut("V004", lambda g: e(g, "e_01").update(target="node_that_does_not_exist"))
mut("V005", lambda g: e(g, "e_01").update(target=e(g, "e_01")["source"]))
mut("V006", lambda g: n(g, "comp_bm25").update(parent_id="missing_parent"))
def v007(g):
    n(g, "stage_retrieval")["parent_id"] = "comp_bm25"
mut("V007", v007)
mut("V008", lambda g: n(g, "comp_bm25")["evidence_ids"].append("ev_999"))
def v009(g):
    ev(g, "ev_03")["verification"] = "failed"
mut("V009", v009)
mut("V010", lambda g: n(g, "algo_score_fusion").update(reused_from="Someone, 2020"))
mut("V011", lambda g: next(r for r in g["reproducibility"] if r["key"] == "hardware").update(value="8x A100"))
mut("V012", lambda g: ev(g, "ev_01").update(char_start=50, char_end=10))
mut("V013", lambda g: ev(g, "ev_01").update(block_id="b_missing"), use_doc=True)
mut("V014", lambda g: g["paper"].update(source_sha256="f" * 64), use_doc=True)
mut("V015", lambda g: g["reproducibility"][0]["node_ids"].append("ghost_node"))
mut("V016", lambda g: ev(g, "ev_01").update(char_start=0, char_end=20), use_doc=True)


def w001(g):
    iso = copy.deepcopy(n(g, "dataset_nq_test"))
    iso.update(id="dataset_isolated", name="Isolated dataset")
    g["nodes"].append(iso)
mut("W001", w001)
mut("W002", lambda g: e(g, "e_01").update(provenance="inferred", evidence_ids=[]))
def w003(g):
    back = copy.deepcopy(e(g, "e_01"))
    back.update(id="e_back", source=back["target"], target=back["source"])
    g["edges"].append(back)
mut("W003", w003)
mut("W004", lambda g: n(g, "comp_faiss_index").update(name=n(g, "comp_bm25")["name"]))
def w005(g):
    up = copy.deepcopy(e(g, "e_01"))
    up.update(id="e_to_parent", source="comp_bm25", target="stage_retrieval")
    g["edges"].append(up)
mut("W005", w005)
mut("W006", lambda g: g["layout"]["positions"].update(ghost_node={"x": 0, "y": 0}))
