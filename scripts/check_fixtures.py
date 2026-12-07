"""Validate fixtures: JSON Schema + MethodGraph semantic rules (V-codes / W-codes).

This is the *reference implementation* of docs/graph-schema.md section 6.
The Rust validator (src-tauri/src/graph/validate.rs) must produce the same
codes for the same inputs; tests/fixtures/invalid/ holds one file per rule.

Usage:
    python scripts/check_fixtures.py                 # all fixtures
    python scripts/check_fixtures.py path/to/graph.json --document path/to/normalized-document.json
Exit code 1 if any error (V-code). Warnings (W-code) never fail.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schemas"


def load(p: Path) -> dict:
    return json.loads(p.read_text())


def schema_errors(instance: dict, schema_name: str) -> list[str]:
    v = Draft202012Validator(load(SCHEMAS / schema_name))
    return [f"SCHEMA {'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in v.iter_errors(instance)]


def semantic_check(g: dict, doc: dict | None = None) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []

    def dupes(items, label, code):
        seen = set()
        for it in items:
            if it["id"] in seen:
                errs.append(f"{code} duplicate {label} id '{it['id']}'")
            seen.add(it["id"])
        return seen

    node_ids = dupes(g["nodes"], "node", "V001")
    dupes(g["edges"], "edge", "V002")
    ev_ids = dupes(g["evidence"], "evidence", "V003")
    ev_by_id = {e["id"]: e for e in g["evidence"]}
    nodes = {n["id"]: n for n in g["nodes"]}

    for e in g["edges"]:
        for end in ("source", "target"):
            if e[end] not in node_ids:
                errs.append(f"V004 edge '{e['id']}' {end} '{e[end]}' is not a node")
        if e["source"] == e["target"]:
            errs.append(f"V005 edge '{e['id']}' is a self-loop")

    for n in g["nodes"]:
        p = n["parent_id"]
        if p is not None and (p not in node_ids or p == n["id"]):
            errs.append(f"V006 node '{n['id']}' has invalid parent_id '{p}'")
    # V007 parent cycles
    for n in g["nodes"]:
        seen, cur = set(), n["id"]
        while cur is not None and cur in nodes:
            if cur in seen:
                errs.append(f"V007 parent cycle through '{n['id']}'")
                break
            seen.add(cur)
            cur = nodes[cur]["parent_id"]

    def check_refs(owner: str, ids: list[str]):
        for i in ids:
            if i not in ev_ids:
                errs.append(f"V008 {owner} references missing evidence '{i}'")

    for n in g["nodes"]:
        check_refs(f"node '{n['id']}'", n["evidence_ids"])
        for a in n["attributes"]:
            check_refs(f"node '{n['id']}' attribute '{a['key']}'", a["evidence_ids"])
            if a["provenance"] == "explicit" and not a["evidence_ids"]:
                errs.append(f"V009 explicit attribute '{a['key']}' on '{n['id']}' has no evidence")
        for s in n["notation"]:
            check_refs(f"node '{n['id']}' notation '{s['symbol']}'", s["evidence_ids"])
        if n.get("reused_from") and n["contribution"] != "reused":
            errs.append(f"V010 node '{n['id']}' has reused_from but contribution='{n['contribution']}'")
    for e in g["edges"]:
        check_refs(f"edge '{e['id']}'", e["evidence_ids"])

    good = {"exact", "fuzzy", "manual"}
    for item, label in [(n, "node") for n in g["nodes"]] + [(e, "edge") for e in g["edges"]]:
        if item["provenance"] == "explicit":
            ok = [i for i in item["evidence_ids"] if i in ev_by_id and ev_by_id[i]["verification"] in good]
            if not ok:
                errs.append(f"V009 explicit {label} '{item['id']}' has no verified evidence")
        if item["provenance"] == "inferred" and not item["evidence_ids"]:
            warns.append(f"W002 inferred {label} '{item['id']}' has no supporting evidence")

    for r in g["reproducibility"]:
        if r["status"] == "not_found" and (r["value"] is not None or r["evidence_ids"]):
            errs.append(f"V011 repro '{r['key']}' is not_found but has value/evidence")
        if r["status"] in ("found", "partial") and (r["value"] is None or not r["evidence_ids"]):
            errs.append(f"V011 repro '{r['key']}' is {r['status']} but lacks value or evidence")
        check_refs(f"repro '{r['key']}'", r["evidence_ids"])
        for nid in r.get("node_ids", []):
            if nid not in node_ids:
                errs.append(f"V015 repro '{r['key']}' references missing node '{nid}'")

    for ev in g["evidence"]:
        if ev["char_start"] is not None and ev["char_end"] is not None and ev["char_end"] < ev["char_start"]:
            errs.append(f"V012 evidence '{ev['id']}' has char_end < char_start")
        if ev["kind"] != "manual" and ev["block_id"] is None:
            errs.append(f"V013 evidence '{ev['id']}' kind={ev['kind']} needs a block_id")

    if doc is not None:
        if g["paper"]["document_id"] != doc["document_id"]:
            errs.append("V014 graph.paper.document_id does not match document")
        if g["paper"]["source_sha256"] != doc["source"]["sha256"]:
            errs.append("V014 graph.paper.source_sha256 does not match document source")
        blocks = {b["id"]: b for b in doc["blocks"]}
        for ev in g["evidence"]:
            b = ev["block_id"]
            if b is not None and b not in blocks:
                errs.append(f"V013 evidence '{ev['id']}' block '{b}' not in document")
            elif b is not None and ev["char_start"] is not None:
                span = blocks[b]["text"][ev["char_start"]:ev["char_end"]]
                if ev["verification"] == "exact" and " ".join(span.split()) != " ".join(ev["quote"].split()):
                    errs.append(f"V016 evidence '{ev['id']}' offsets do not select the quote")

    for k in (g.get("layout") or {}).get("positions", {}):
        if k not in node_ids:
            warns.append(f"W006 layout position for unknown node '{k}'")

    # warnings
    degree = defaultdict(int)
    for e in g["edges"]:
        degree[e["source"]] += 1
        degree[e["target"]] += 1
    has_children = {n["parent_id"] for n in g["nodes"] if n["parent_id"]}
    for n in g["nodes"]:
        if degree[n["id"]] == 0 and n["id"] not in has_children:
            warns.append(f"W001 node '{n['id']}' is isolated (no edges, no children)")
    adj = defaultdict(list)
    for e in g["edges"]:
        if e["type"] == "data_flow":
            adj[e["source"]].append(e["target"])
    state: dict[str, int] = {}

    def dfs(u: str) -> bool:
        state[u] = 1
        for v in adj[u]:
            if state.get(v) == 1 or (state.get(v) is None and dfs(v)):
                return True
        state[u] = 2
        return False

    if any(state.get(n) is None and dfs(n) for n in list(adj)):
        warns.append("W003 data_flow edges contain a cycle (may be legitimate, e.g. iterative refinement)")
    names = defaultdict(list)
    for n in g["nodes"]:
        names[(n["type"], n["name"].strip().lower())].append(n["id"])
    for (t, name), ids in names.items():
        if len(ids) > 1:
            warns.append(f"W004 possible duplicate {t} '{name}': {ids}")
    for e in g["edges"]:
        s, t = nodes.get(e["source"]), nodes.get(e["target"])
        if s and t and (s["parent_id"] == t["id"] or t["parent_id"] == s["id"]):
            warns.append(f"W005 edge '{e['id']}' connects a node to its own parent; use parent_id for containment")
    return errs, warns


def run(graph_path: Path, doc_path: Path | None) -> int:
    g = load(graph_path)
    doc = load(doc_path) if doc_path else None
    errs = schema_errors(g, "graph.schema.json")
    if doc is not None:
        errs += [f"DOC {m}" for m in schema_errors(doc, "document.schema.json")]
    warns: list[str] = []
    if not errs:  # semantic rules assume schema-valid input
        e2, warns = semantic_check(g, doc)
        errs += e2
    print(f"{graph_path.relative_to(ROOT) if graph_path.is_relative_to(ROOT) else graph_path}: "
          f"{len(g.get('nodes', []))} nodes, {len(g.get('edges', []))} edges -> {len(errs)} errors, {len(warns)} warnings")
    for m in errs:
        print("  ERROR", m)
    for m in warns:
        print("  warn ", m)
    return 1 if errs else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("graph", nargs="?")
    ap.add_argument("--document")
    a = ap.parse_args()
    if a.graph:
        return run(Path(a.graph), Path(a.document) if a.document else None)
    rc = 0
    for gp in sorted((ROOT / "fixtures" / "expected-graphs").glob("*.graph.json")):
        slug = gp.name.removesuffix(".graph.json")
        dp = ROOT / "fixtures" / "papers" / slug / "normalized-document.json"
        rc |= run(gp, dp if dp.exists() else None)
    return rc


if __name__ == "__main__":
    sys.exit(main())
