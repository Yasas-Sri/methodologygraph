"""JSON Lines protocol loop (docs/architecture.md §5, schemas/worker-protocol.schema.json).

Rust writes one request per line to stdin; the worker writes events to stdout: zero or more
`progress`, then exactly one `result` or `error` per request. `health`, `cancel` and
`shutdown` are answered at once; long methods run one at a time, in order, on a job thread and
check `ctx.cancelled()` cooperatively. Nothing a client sends can crash the loop: bad input
becomes a `bad_request` error, a failing handler an `internal` error.
"""

from __future__ import annotations

import json
import platform
import queue
import sys
import threading
import traceback
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, TextIO

from pydantic import BaseModel, ConfigDict, ValidationError

from methodgraph_worker import __version__
from methodgraph_worker.models.generated.worker import Request

IMMEDIATE = {"health", "cancel", "shutdown"}
# Used as the event id when a line has no usable request id (e.g. invalid JSON).
UNKNOWN_ID = "unknown"


class WorkerError(Exception):
    """A failure to report as an `error` event with a protocol error code."""

    def __init__(self, code: str, message: str, retryable: bool = False, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details


class Cancelled(WorkerError):
    def __init__(self) -> None:
        super().__init__("cancelled", "Cancelled.", retryable=True)


@dataclass
class JobContext:
    id: str
    _emit: Callable[[dict[str, Any]], None]
    _cancel: threading.Event = field(default_factory=threading.Event)

    def progress(self, stage: str, current: int, total: int | None, message: str) -> None:
        self._emit(
            {"kind": "progress", "id": self.id, "stage": stage, "current": current, "total": total, "message": message}
        )

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def check_cancelled(self) -> None:
        """Raise `Cancelled` if a cancel arrived; call between pages / LLM calls."""
        if self._cancel.is_set():
            raise Cancelled()


Handler = Callable[[dict[str, Any], JobContext], dict[str, Any]]


class CancelParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: str


@dataclass
class _Job:
    request: Request
    ctx: JobContext


class Worker:
    def __init__(self, out: TextIO, handlers: dict[str, Handler] | None = None):
        self._out = out
        self._handlers = handlers or {}
        self._write_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._queue: queue.Queue[_Job | None] = queue.Queue()
        self._pending: list[_Job] = []  # queued, not started
        self._running: _Job | None = None
        self._thread = threading.Thread(target=self._run_jobs, name="jobs", daemon=True)

    # ---- output ------------------------------------------------------------------------------

    def _emit(self, event: dict[str, Any]) -> None:
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        with self._write_lock:
            self._out.write(line + "\n")
            self._out.flush()

    def _error(self, id_: str, err: WorkerError) -> None:
        event: dict[str, Any] = {
            "kind": "error",
            "id": id_,
            "code": err.code,
            "message": err.message,
            "retryable": err.retryable,
        }
        if err.details is not None:
            event["details"] = err.details
        self._emit(event)

    # ---- main loop ---------------------------------------------------------------------------

    def run(self, inp: Iterable[str]) -> None:
        """Read requests until `shutdown` or end of input, then finish and return."""
        self._thread.start()
        try:
            for line in inp:
                if line.strip() and self._handle_line(line) == "shutdown":
                    return
            self._stop()  # stdin closed: Rust went away; stop without a reply
        finally:
            self._queue.put(None)

    def _handle_line(self, line: str) -> str | None:
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as e:
            self._error(UNKNOWN_ID, WorkerError("bad_request", f"Invalid JSON: {e.msg} (column {e.colno})."))
            return None
        id_ = raw.get("id") if isinstance(raw, dict) else None
        id_ = id_ if isinstance(id_, str) and 0 < len(id_) <= 64 else UNKNOWN_ID
        try:
            request = Request.model_validate(raw)
        except ValidationError as e:
            problems = "; ".join(f"{'.'.join(map(str, x['loc'])) or 'message'}: {x['msg']}" for x in e.errors())
            self._error(id_, WorkerError("bad_request", f"Invalid request: {problems}"))
            return None

        method = request.method.value
        if method == "health":
            self._emit({"kind": "result", "id": id_, "result": self._health()})
        elif method == "cancel":
            self._cancel(id_, request.params)
        elif method == "shutdown":
            self._stop()
            self._emit({"kind": "result", "id": id_, "result": {}})
            return "shutdown"
        elif method not in self._handlers:
            self._error(id_, WorkerError("bad_request", f"Method '{method}' is not available in this worker."))
        else:
            job = _Job(request, JobContext(id_, self._emit))
            with self._state_lock:
                self._pending.append(job)
            self._queue.put(job)
        return None

    def _health(self) -> dict[str, Any]:
        return {"version": __version__, "parsers": [], "python": platform.python_version()}

    def _cancel(self, id_: str, params: dict[str, Any]) -> None:
        try:
            target = CancelParams.model_validate(params).target_id
        except ValidationError:
            self._error(id_, WorkerError("bad_request", "cancel needs params {target_id}."))
            return
        with self._state_lock:
            queued = next((j for j in self._pending if j.ctx.id == target), None)
            running = self._running if self._running and self._running.ctx.id == target else None
            if queued:
                self._pending.remove(queued)
        if queued:  # never started: it ends here
            queued.ctx._cancel.set()
            self._error(target, Cancelled())
        elif running:  # it ends when the handler next checks
            running.ctx._cancel.set()
        self._emit({"kind": "result", "id": id_, "result": {"found": bool(queued or running)}})

    def _stop(self) -> None:
        """Cancel everything, wait for the running job to end."""
        with self._state_lock:
            dropped, self._pending = self._pending, []
            running = self._running
        for job in dropped:
            job.ctx._cancel.set()
            self._error(job.ctx.id, Cancelled())
        if running:
            running.ctx._cancel.set()
        self._queue.put(None)
        self._thread.join()

    # ---- job thread --------------------------------------------------------------------------

    def _run_jobs(self) -> None:
        while (job := self._queue.get()) is not None:
            with self._state_lock:
                if job not in self._pending:
                    continue  # cancelled while queued; already answered
                self._pending.remove(job)
                self._running = job
            try:
                result = self._handlers[job.request.method.value](job.request.params, job.ctx)
                self._emit({"kind": "result", "id": job.ctx.id, "result": result})
            except WorkerError as e:
                self._error(job.ctx.id, e)
            except Exception as e:  # a handler bug must not kill the worker
                traceback.print_exc(file=sys.stderr)
                self._error(job.ctx.id, WorkerError("internal", f"{type(e).__name__}: {e}"))
            finally:
                with self._state_lock:
                    self._running = None
