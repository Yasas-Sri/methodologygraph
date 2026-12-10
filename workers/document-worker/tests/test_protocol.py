"""P2-01: drive the protocol loop through real pipes. Every event the worker writes is checked
against schemas/worker-protocol.schema.json."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from methodgraph_worker.protocol import JobContext, Worker

SCHEMA = json.loads((Path(__file__).parents[3] / "schemas/worker-protocol.schema.json").read_text())
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)


def long_task(params: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
    """Dummy long task: ticks until cancelled or `ticks` are done."""
    ticks = int(params.get("ticks", 1000))
    for i in range(ticks):
        ctx.check_cancelled()
        ctx.progress("dummy", i + 1, ticks, f"tick {i + 1}")
        time.sleep(0.01)
    return {"ticks": ticks}


def crashing_task(params: dict[str, Any], ctx: JobContext) -> dict[str, Any]:
    raise RuntimeError("boom")


class Pipes:
    """The worker on a thread, talking over two real OS pipes."""

    def __init__(self) -> None:
        in_r, self._in_w = os.pipe()
        out_r, out_w = os.pipe()
        self._to_worker = os.fdopen(self._in_w, "w", buffering=1)
        worker_in = os.fdopen(in_r, "r")
        worker_out = os.fdopen(out_w, "w")
        self._from_worker = os.fdopen(out_r, "r")
        handlers = {"parse_document": long_task, "extract_graph": crashing_task}
        self.thread = threading.Thread(
            target=lambda: (Worker(worker_out, handlers).run(worker_in), worker_out.close()), daemon=True
        )
        self.thread.start()
        self.events: queue.Queue[dict[str, Any]] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self._from_worker:
            event = json.loads(line)
            VALIDATOR.validate(event)  # raises in the reader; next() then times out
            self.events.put(event)

    def send(self, msg: dict[str, Any] | str) -> None:
        self._to_worker.write((msg if isinstance(msg, str) else json.dumps(msg)) + "\n")

    def request(self, id_: str, method: str, params: dict[str, Any] | None = None) -> None:
        self.send({"kind": "request", "id": id_, "method": method, "params": params or {}})

    def next(self, timeout: float = 5) -> dict[str, Any]:
        return self.events.get(timeout=timeout)

    def until_terminal(self, id_: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Events for `id_` up to its result/error (other ids are kept for later)."""
        seen, others = [], []
        while True:
            e = self.next()
            if e["id"] != id_:
                others.append(e)
                continue
            if e["kind"] in ("result", "error"):
                for o in others:
                    self.events.put(o)
                return seen, e
            seen.append(e)

    def close(self) -> None:
        self._to_worker.close()
        self.thread.join(timeout=5)


@pytest.fixture
def worker():
    p = Pipes()
    yield p
    p.close()


def test_health(worker: Pipes) -> None:
    worker.request("h1", "health")
    e = worker.next()
    assert e["kind"] == "result" and e["id"] == "h1"
    assert set(e["result"]) == {"version", "parsers", "python"}


def test_invalid_json_is_a_bad_request_not_a_crash(worker: Pipes) -> None:
    worker.send("{not json")
    e = worker.next()
    assert (e["kind"], e["id"], e["code"]) == ("error", "unknown", "bad_request")
    worker.request("h2", "health")
    assert worker.next()["id"] == "h2", "still alive"


@pytest.mark.parametrize(
    "msg",
    [
        {"kind": "request", "id": "r1", "method": "fly_to_moon", "params": {}},
        {"kind": "request", "id": "r1", "method": "health"},  # no params
        {"kind": "request", "id": "r1", "method": "health", "params": {}, "extra": 1},
        {"kind": "result", "id": "r1", "result": {}},  # not a request
        ["a", "list"],
    ],
)
def test_bad_requests(worker: Pipes, msg: Any) -> None:
    worker.send(msg)
    e = worker.next()
    assert e["kind"] == "error" and e["code"] == "bad_request"
    assert e["id"] == ("r1" if isinstance(msg, dict) else "unknown")


def test_known_method_without_a_handler() -> None:
    out_r, out_w = os.pipe()
    with os.fdopen(out_w, "w") as out:
        Worker(out).run(iter(['{"kind":"request","id":"p1","method":"parse_document","params":{}}\n']))
    with os.fdopen(out_r) as r:
        e = json.loads(r.readline())
    assert (e["id"], e["code"]) == ("p1", "bad_request")
    assert "not available" in e["message"]


def test_long_task_reports_progress_and_finishes(worker: Pipes) -> None:
    worker.request("j1", "parse_document", {"ticks": 3})
    progress, end = worker.until_terminal("j1")
    assert [p["current"] for p in progress] == [1, 2, 3]
    assert end == {"kind": "result", "id": "j1", "result": {"ticks": 3}}


def test_cancel_a_running_task(worker: Pipes) -> None:
    worker.request("j1", "parse_document")
    first = worker.next()
    assert first["kind"] == "progress", "running"
    worker.request("c1", "cancel", {"target_id": "j1"})
    _, cancel_reply = worker.until_terminal("c1")
    assert cancel_reply["result"] == {"found": True}
    _, end = worker.until_terminal("j1")
    assert (end["kind"], end["code"], end["retryable"]) == ("error", "cancelled", True)


def test_cancel_a_queued_task_and_an_unknown_one(worker: Pipes) -> None:
    worker.request("j1", "parse_document", {"ticks": 30})
    worker.request("j2", "parse_document", {"ticks": 3})
    worker.request("c1", "cancel", {"target_id": "j2"})
    _, end2 = worker.until_terminal("j2")
    assert end2["code"] == "cancelled"
    _, end1 = worker.until_terminal("j1")
    assert end1["kind"] == "result", "the running job is unaffected"
    worker.request("c2", "cancel", {"target_id": "nope"})
    assert worker.until_terminal("c2")[1]["result"] == {"found": False}
    worker.request("c3", "cancel", {})
    assert worker.until_terminal("c3")[1]["code"] == "bad_request"


def test_handler_exception_becomes_internal_error(worker: Pipes) -> None:
    worker.request("x1", "extract_graph", {})
    _, end = worker.until_terminal("x1")
    assert (end["code"], end["message"]) == ("internal", "RuntimeError: boom")
    worker.request("h3", "health")
    assert worker.until_terminal("h3")[1]["kind"] == "result"


def test_health_answers_while_a_job_runs(worker: Pipes) -> None:
    worker.request("j1", "parse_document", {"ticks": 50})
    worker.request("h4", "health")
    _, end = worker.until_terminal("h4")
    assert end["kind"] == "result"
    worker.request("c1", "cancel", {"target_id": "j1"})


def test_shutdown_cancels_work_replies_and_returns(worker: Pipes) -> None:
    worker.request("j1", "parse_document")
    worker.request("j2", "parse_document")
    assert worker.next()["id"] == "j1"  # j1 is running
    worker.request("s1", "shutdown")
    ends = {}
    while len(ends) < 3:
        e = worker.next()
        if e["kind"] in ("result", "error"):
            ends[e["id"]] = e
    assert ends["j1"]["code"] == ends["j2"]["code"] == "cancelled"
    assert ends["s1"] == {"kind": "result", "id": "s1", "result": {}}
    worker.thread.join(timeout=5)
    assert not worker.thread.is_alive()


def test_real_process_health_and_shutdown() -> None:
    lines = [
        {"kind": "request", "id": "h1", "method": "health", "params": {}},
        {"kind": "request", "id": "s1", "method": "shutdown", "params": {}},
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "methodgraph_worker"],
        input="".join(json.dumps(m) + "\n" for m in lines),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    events = [json.loads(line) for line in proc.stdout.splitlines()]
    for e in events:
        VALIDATOR.validate(e)
    assert [(e["id"], e["kind"]) for e in events] == [("h1", "result"), ("s1", "result")]


def test_closing_stdin_stops_the_worker() -> None:
    p = Pipes()
    p.request("j1", "parse_document")
    assert p.next()["kind"] == "progress"
    p.close()  # Rust went away: the running job is cancelled, the loop returns
    assert not p.thread.is_alive()
    _, end = p.until_terminal("j1")
    assert end["code"] == "cancelled"


def test_test_jobs_only_with_the_env_var() -> None:
    req = json.dumps({"kind": "request", "id": "p1", "method": "parse_document", "params": {"ticks": 1}}) + "\n"

    def last_event(env: dict[str, str]) -> dict[str, Any]:
        """Send one request and keep stdin open until its terminal event (EOF would cancel it)."""
        proc = subprocess.Popen(
            [sys.executable, "-m", "methodgraph_worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=env,
        )
        assert proc.stdin and proc.stdout
        proc.stdin.write(req)
        proc.stdin.flush()
        while (event := json.loads(proc.stdout.readline()))["kind"] == "progress":
            pass
        proc.stdin.close()
        proc.wait(timeout=10)
        return event

    base = {k: v for k, v in os.environ.items() if k != "METHODGRAPH_WORKER_TEST_JOBS"}
    assert last_event(base)["code"] == "bad_request"
    assert last_event({**base, "METHODGRAPH_WORKER_TEST_JOBS": "1"}) == {
        "kind": "result",
        "id": "p1",
        "result": {"ticks": 1},
    }
