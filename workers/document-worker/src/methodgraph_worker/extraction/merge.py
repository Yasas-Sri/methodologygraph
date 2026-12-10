"""E5: merge node candidates from all batches (extraction-pipeline.md E5). Deterministic, no LLM."""

from __future__ import annotations

import re
import string
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

FUZZY_THRESHOLD = 85
CONFLICT_NOTE = "conflicting values reported"
PREFIX = {"component": "comp", "algorithm": "algo", "preprocessing": "prep"}  # other types use the type name
_PUNCT = str.maketrans(string.punctuation, " " * len(string.punctuation))
_DROP = {"the", "our", "proposed"}


def normalize(name: str) -> str:
    """Punctuation becomes a space, so "cross-encoder" reads as "cross encoder"."""
    words = name.lower().translate(_PUNCT).split()
    return " ".join(w for w in words if w not in _DROP)


def _key(name: str) -> str:
    """Match key: also ignores spacing, so "re-ranker", "re ranker" and "reranker" are one name."""
    return normalize(name).replace(" ", "")


@dataclass
class MergeResult:
    nodes: list[dict[str, Any]] = field(
        default_factory=list
    )  # candidate shape + `id`; attributes/notation carry `evidence` lists
    possible_duplicates: list[list[str]] = field(default_factory=list)  # for run.json


@dataclass
class _Group:
    node: dict[str, Any]
    names: set[str]  # member name keys
    keys: set[str]  # member name and alias keys

    def matches(self, c: dict[str, Any]) -> bool:
        if c["type"] != self.node["type"]:
            return False
        return _key(c["name"]) in self.keys or any(_key(a) in self.names for a in c["aliases"])


def _union(into: list[Any], items: list[Any], key: Any = lambda x: x) -> None:
    seen = {key(x) for x in into}
    for x in items:
        if key(x) not in seen:
            seen.add(key(x))
            into.append(x)


def _absorb(node: dict[str, Any], c: dict[str, Any]) -> None:
    _union(node["aliases"], [a for a in [c["name"], *c["aliases"]] if a != node["name"]])
    for f, unknown in (("description", ""), ("contribution", "unknown"), ("reused_from", None), ("phase", "unknown")):
        if node[f] == unknown:
            node[f] = c[f]
    _union(node["inputs"], c["inputs"])
    _union(node["outputs"], c["outputs"])
    _union(node["evidence"], c["evidence"], lambda e: (e["passage_id"], e["quote"]))
    _union(node["missing"], c["missing"], lambda m: (m["field"], m["note"]))
    _merge_quoted(node["notation"], c["notation"], lambda n: (n["symbol"], n["meaning"]))
    _merge_quoted(node["attributes"], c["attributes"], lambda a: (a["key"], str(a["value"])))
    if c["stated"] == "explicit":
        node["stated"] = "explicit"


def _quoted(item: dict[str, Any]) -> dict[str, Any]:
    """Candidate attribute/notation (one passage_id + quote) -> merged form with an `evidence` list."""
    rest = {k: v for k, v in item.items() if k not in ("passage_id", "quote")}
    return {**rest, "evidence": [{"passage_id": item["passage_id"], "quote": item["quote"]}]}


def _merge_quoted(into: list[dict[str, Any]], items: list[dict[str, Any]], key: Any) -> None:
    """Same item reported twice keeps every quote, so E7 can verify whichever one matches."""
    for item in map(_quoted, items):
        same = next((x for x in into if key(x) == key(item)), None)
        if same is None:
            into.append(item)
        else:
            _union(same["evidence"], item["evidence"], lambda e: (e["passage_id"], e["quote"]))


def _flag_conflicts(node: dict[str, Any]) -> None:
    keys = [a["key"] for a in node["attributes"]]
    conflicts = [{"field": k, "note": CONFLICT_NOTE} for k in dict.fromkeys(keys) if keys.count(k) > 1]
    _union(node["missing"], conflicts, lambda m: (m["field"], m["note"]))


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40].rstrip("_") or "node"


def new_id(node_type: str, name: str, used: set[str]) -> str:
    """`<type-prefix>_<slug>`, with `_2`, `_3` when taken; adds the id to `used`."""
    base = f"{PREFIX.get(node_type, node_type)}_{_slug(name)}"
    node_id, n = base, 1
    while node_id in used:
        n += 1
        node_id = f"{base}_{n}"
    used.add(node_id)
    return node_id


def merge(candidates: list[dict[str, Any]]) -> MergeResult:
    groups: list[_Group] = []
    for c in candidates:
        group = next((g for g in groups if g.matches(c)), None)
        if group is None:
            node = {k: list(v) if isinstance(v, list) else v for k, v in c.items() if k not in ("local_id", "batch_id")}
            node["aliases"] = [a for a in dict.fromkeys(node["aliases"]) if a != node["name"]]
            node["attributes"], node["notation"] = [], []
            _merge_quoted(node["attributes"], c["attributes"], lambda a: (a["key"], str(a["value"])))
            _merge_quoted(node["notation"], c["notation"], lambda n: (n["symbol"], n["meaning"]))
            groups.append(_Group(node, set(), set()))
            group = groups[-1]
        else:
            _absorb(group.node, c)
        group.names.add(_key(c["name"]))
        group.keys |= {_key(c["name"]), *(_key(a) for a in c["aliases"])}

    result = MergeResult()
    used: set[str] = set()
    for g in groups:
        _flag_conflicts(g.node)
        result.nodes.append({"id": new_id(g.node["type"], g.node["name"], used), **g.node})

    for i, a in enumerate(result.nodes):
        for b in result.nodes[i + 1 :]:
            if a["type"] == b["type"]:
                na, nb = normalize(a["name"]), normalize(b["name"])
                if fuzz.token_set_ratio(na, nb) >= FUZZY_THRESHOLD:
                    result.possible_duplicates.append([a["id"], b["id"]])
    return result
