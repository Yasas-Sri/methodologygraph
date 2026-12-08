# GENERATED from schemas/document.schema.json — do not edit. Run scripts/gen_types.sh.

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, RootModel
from typing import Any, Literal


class Kind(Enum):
    pdf = "pdf"
    latex = "latex"
    text = "text"


class Source(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    kind: Kind
    sha256: str = Field(..., pattern="^[a-f0-9]{64}$")
    filename: str
    page_count: int | None = Field(..., ge=0)
    text_extractable: bool | None = Field(None, description="false for image-only PDFs (no OCR in MVP)")


class Parser(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    name: str
    version: str
    options: dict[str, Any] | None = None


class Metadata(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    title: str | None
    authors: list[str]
    abstract: str | None
    year: int | None = None
    arxiv_id: str | None = None
    doi: str | None = None


class Role(Enum):
    abstract = "abstract"
    introduction = "introduction"
    related_work = "related_work"
    method = "method"
    experiments = "experiments"
    results = "results"
    discussion = "discussion"
    conclusion = "conclusion"
    appendix = "appendix"
    references = "references"
    other = "other"


class Kind1(Enum):
    paragraph = "paragraph"
    heading = "heading"
    equation = "equation"
    caption = "caption"
    table = "table"
    figure = "figure"
    list_item = "list_item"
    footnote = "footnote"
    reference = "reference"
    other = "other"


class Bbox(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    page: int = Field(..., ge=1)
    x0: float
    y0: float
    x1: float
    y1: float


class Warning(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    code: str
    message: str
    page: int | None = None


class Id(RootModel[str]):
    root: str = Field(..., max_length=80, pattern="^[a-z][a-z0-9_]*$")


class Section(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    id: Id
    heading: str
    number: str | None = Field(..., description="e.g. '3.2' if printed")
    level: int = Field(..., ge=1, le=6)
    parent_id: Id | None
    role: Role = Field(..., description="Coarse role guess used to rank passages for extraction.")
    block_ids: list[Id]


class Block(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    id: Id
    kind: Kind1
    text: str
    latex: str | None = Field(None, description="Equation source when the parser recovers it")
    section_id: Id | None
    page: int | None = Field(..., ge=1)
    bbox: Bbox | None
    label: str | None = Field(None, description="e.g. 'Figure 2', 'Eq. (3)', 'Table 1'")


class Document(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    schema_version: Literal["1.0"]
    document_id: Id
    source: Source
    parser: Parser
    metadata: Metadata
    sections: list[Section]
    blocks: list[Block]
    warnings: list[Warning]
