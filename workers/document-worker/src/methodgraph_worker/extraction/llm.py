"""One validated model call (CLAUDE.md rule 3): parse the JSON, check it against the schema, and
on failure make exactly one repair call. Shared by E4, E6, E8 and E9."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema

from methodgraph_worker.fsutil import write_json_atomic
from methodgraph_worker.prompts import load
from methodgraph_worker.providers import LLMRequest, Provider

MAX_ERRORS_SHOWN = 10
_FENCE = re.compile(r"```(?:json)?\s*\n(.*?)```", re.S)

# Extra checks a schema in the structured-output subset can't express; return problems found.
Check = Callable[[Any], list[str]]


class InvalidResponse(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def parse_json(text: str) -> Any:
    """The JSON in a response. Models sometimes wrap it in a code fence or a sentence; only the
    JSON is taken, and it is still validated."""
    candidates = [text.strip(), *(m.strip() for m in _FENCE.findall(text))]
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        candidates.append(text[start : end + 1])
    for c in candidates:
        try:
            return json.loads(c)
        except ValueError:
            continue
    raise InvalidResponse(["the response is not JSON"])


def problems(data: Any, schema: dict[str, Any], check: Check | None = None) -> list[str]:
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    found = [f"{e.json_path}: {e.message}" for e in errors]
    if not found and check:
        found = check(data)
    return found


def validated(text: str, schema: dict[str, Any], check: Check | None = None) -> Any:
    data = parse_json(text)
    if found := problems(data, schema, check):
        raise InvalidResponse(found)
    return data


def repair_request(req: LLMRequest, previous: str, found: list[str]) -> LLMRequest:
    shown = found[:MAX_ERRORS_SHOWN] + (
        [f"… and {len(found) - MAX_ERRORS_SHOWN} more"] if len(found) > MAX_ERRORS_SHOWN else []
    )
    tail = load("repair_json").render(previous_response=previous, errors="\n".join(f"- {p}" for p in shown))
    return LLMRequest(
        f"{req.prompt_id}+{tail.prompt_id}",
        f"{req.prompt_version}+{tail.prompt_version}",
        req.system,
        f"{req.user}\n\n{tail.user}",
        req.schema,
        req.schema_name,
        req.max_tokens,
    )


@dataclass
class RawLog:
    """`<stage>.raw.json`: every response, in order, with its batch and attempt."""

    path: Path
    entries: list[dict[str, Any]] = field(default_factory=list)

    def append(self, batch_id: str, attempt: str, response: str) -> None:
        self.entries.append({"batch_id": batch_id, "attempt": attempt, "response": response})
        write_json_atomic(self.path, self.entries)


@dataclass
class CallResult:
    data: Any | None  # None when the response stayed invalid after the repair
    repaired: bool
    problems: list[str]


def call(provider: Provider, req: LLMRequest, batch_id: str, log: RawLog, check: Check | None = None) -> CallResult:
    """Provider errors (unreachable, refused key…) propagate: they end the run, not the batch."""
    if req.schema is None:
        raise ValueError(f"{req.prompt_id} has no response schema")
    text = provider.complete(req)
    log.append(batch_id, "initial", text)
    try:
        return CallResult(validated(text, req.schema, check), False, [])
    except InvalidResponse as e:
        first = e.problems
    text = provider.complete(repair_request(req, text, first))
    log.append(batch_id, "repair", text)
    try:
        return CallResult(validated(text, req.schema, check), True, [])
    except InvalidResponse as e:
        return CallResult(None, True, e.problems)
