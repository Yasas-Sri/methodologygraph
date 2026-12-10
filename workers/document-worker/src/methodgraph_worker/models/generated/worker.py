# GENERATED from schemas/worker-protocol.schema.json — do not edit. Run scripts/gen_types.sh.

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, RootModel
from enum import Enum
from typing import Any, Literal


class RequestId(RootModel[str]):
    root: str = Field(..., max_length=64, min_length=1)


class Method(Enum):
    health = "health"
    parse_document = "parse_document"
    extract_graph = "extract_graph"
    test_provider = "test_provider"
    cancel = "cancel"
    shutdown = "shutdown"


class Request(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["request"]
    id: RequestId
    method: Method
    params: dict[str, Any]


class Progress(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["progress"]
    id: RequestId
    stage: str
    current: int = Field(..., ge=0)
    total: int | None = Field(..., ge=0)
    message: str


class Result(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["result"]
    id: RequestId
    result: dict[str, Any]


class Code(Enum):
    bad_request = "bad_request"
    file_not_found = "file_not_found"
    pdf_encrypted = "pdf_encrypted"
    pdf_no_text = "pdf_no_text"
    parser_failed = "parser_failed"
    provider_unreachable = "provider_unreachable"
    provider_error = "provider_error"
    invalid_model_output = "invalid_model_output"
    cancelled = "cancelled"
    internal = "internal"


class Error(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Literal["error"]
    id: RequestId
    code: Code
    message: str
    retryable: bool
    details: dict[str, Any] | None = None


class Kind(Enum):
    openai_compatible = "openai_compatible"
    anthropic = "anthropic"
    replay = "replay"


class StructuredOutput(Enum):
    json_schema = "json_schema"
    json_object = "json_object"
    none = "none"


class Provider(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Kind
    base_url: str
    model: str
    api_key_env: str | None = Field(None, description="Name of env var holding the key. Never the key itself.")
    temperature: float | None = Field(None, description="Not sent for anthropic.", ge=0.0, le=2.0)
    max_tokens: int | None = Field(None, ge=1)
    structured_output: StructuredOutput | None = None
    replay_dir: str | None = Field(None, description="replay kind: directory with provider.json and recorded responses")
    timeout_s: float | None = Field(None, description="Per-request timeout; default 120", gt=0.0)


class WorkerMessage(RootModel[Request | Progress | Result | Error]):
    root: Request | Progress | Result | Error = Field(
        ...,
        description="One JSON object per line (JSON Lines) over the Python worker's stdin/stdout. Rust sends requests; the worker sends events. stderr is free-form logs only. See docs/architecture.md section 5.",
        title="MethodGraph worker protocol message",
    )
