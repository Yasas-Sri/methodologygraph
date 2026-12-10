"""Record replay fixtures: run the extraction pipeline once against a real endpoint and save every
response to tests/fixtures/replay/<paper>/ (extraction-pipeline.md "Replay provider").

Usage (from the repo root; the API key comes from the env var named in the config, never a file):
    uv run --project workers/document-worker python scripts/record_replay.py \\
        --paper hyre-sample --provider-config my-provider.json

The provider config is a worker provider object, e.g.
    {"kind": "openai_compatible", "base_url": "http://127.0.0.1:11434/v1", "model": "qwen3:8b",
     "structured_output": "json_schema", "api_key_env": null}
Its settings (not the key) are saved as provider.json next to the responses, and the base URL's
host is part of every cache key, so it ends up in the repo.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from methodgraph_worker.extraction.pipeline import record
from methodgraph_worker.providers import ProviderConfig, make_provider

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper", required=True, help="folder name under fixtures/papers/")
    ap.add_argument("--provider-config", required=True, type=Path)
    a = ap.parse_args()

    document = ROOT / "fixtures/papers" / a.paper / "normalized-document.json"
    if not document.exists():
        print(f"No {document.relative_to(ROOT)}", file=sys.stderr)
        return 1
    cfg = ProviderConfig.model_validate(json.loads(a.provider_config.read_text()))
    if cfg.kind == "replay":
        print("Record with a real provider, not the replay provider.", file=sys.stderr)
        return 1
    replay_dir = ROOT / "tests/fixtures/replay" / a.paper
    print(f"Recording {a.paper} with {cfg.kind} {cfg.model} at {cfg.host} into {replay_dir.relative_to(ROOT)}/")

    run, graph = record(document, replay_dir, make_provider(cfg))
    print(
        f"{run['calls']} calls, {run['repairs']} repairs, failed batches: {len(run['failed_batches'])}, "
        f"quotes {run['quotes']}, {len(graph['nodes'])} nodes, {len(graph['edges'])} edges"
    )
    for p in run["schema_problems"]:
        print(f"schema: {p}")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "graph.candidate.json"
        out.write_text(json.dumps(graph, indent=2, ensure_ascii=False))
        check = [sys.executable, str(ROOT / "scripts/check_fixtures.py"), str(out), "--document", str(document)]
        return subprocess.run(check, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
