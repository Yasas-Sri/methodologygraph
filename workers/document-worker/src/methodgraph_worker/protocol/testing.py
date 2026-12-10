"""Test-only handlers, enabled by METHODGRAPH_WORKER_TEST_JOBS=1. They let the Rust supervisor's
integration tests run a real worker with a job that takes long enough to be killed or cancelled."""

from __future__ import annotations

import time
from typing import Any

from methodgraph_worker.protocol.loop import Handler, JobContext

ENV_VAR = "METHODGRAPH_WORKER_TEST_JOBS"


def slow_job(params: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
    """Stands in for parse_document: `ticks` steps of 50 ms, cancellable between steps."""
    ticks = int(params.get("ticks", 200))
    for i in range(ticks):
        ctx.check_cancelled()
        ctx.progress("test", i + 1, ticks, f"step {i + 1}/{ticks}")
        time.sleep(0.05)
    return {"ticks": ticks}


TEST_HANDLERS: dict[str, Handler] = {"parse_document": slow_job}
