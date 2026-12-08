"""Run the reference validator (scripts/check_fixtures.py) against the shared fixtures."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from methodgraph_worker import __version__

ROOT = Path(__file__).resolve().parents[3]
INVALID = sorted((ROOT / "tests/fixtures/invalid").glob("*.graph.json"))
HYRE_GRAPH = ROOT / "fixtures/expected-graphs/hyre-sample.graph.json"
HYRE_DOC = ROOT / "fixtures/papers/hyre-sample/normalized-document.json"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_fixtures", ROOT / "scripts/check_fixtures.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()
doc = json.loads(HYRE_DOC.read_text())


def test_version_flag() -> None:
    out = subprocess.run([sys.executable, "-m", "methodgraph_worker", "--version"], capture_output=True, text=True)
    assert out.returncode == 0
    assert out.stdout.strip() == __version__


def test_hyre_fixture_is_clean() -> None:
    graph = json.loads(HYRE_GRAPH.read_text())
    assert checker.schema_errors(graph, "graph.schema.json") == []
    assert checker.schema_errors(doc, "document.schema.json") == []
    assert checker.semantic_check(graph, doc) == ([], [])


def test_every_rule_has_a_fixture() -> None:
    codes = [p.name.split(".")[0] for p in INVALID]
    assert codes == [f"V{i:03}" for i in range(1, 17)] + [f"W{i:03}" for i in range(1, 7)]


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.name.split(".")[0])
def test_invalid_fixture_reports_its_code(path: Path) -> None:
    code = path.name.split(".")[0]
    graph = json.loads(path.read_text())
    assert checker.schema_errors(graph, "graph.schema.json") == []
    errors, warnings = checker.semantic_check(graph, doc)
    if code.startswith("W"):
        assert errors == []
        errors = warnings
    assert any(e.startswith(code) for e in errors), errors
