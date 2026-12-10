"""Prompt files (`prompts/*.md`): versioned header, System/User sections, `{{var}}` slots, and the
response schema each one names (`schemas/llm/*.schema.json`)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from methodgraph_worker.providers import LLMRequest

REPO = Path(__file__).resolve().parents[4]
PROMPTS_DIR = REPO / "prompts"
SCHEMAS_DIR = REPO / "schemas" / "llm"

_HEADER = re.compile(r"\A<!--(.*?)-->", re.S)
_SECTION = re.compile(r"^# (System|User)[ \t]*$", re.M)
_VAR = re.compile(r"\{\{(\w+)\}\}")


class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    prompt_id: str
    version: str
    system: str
    user: str
    schema_name: str | None  # e.g. "node_candidates"; None for `output_schema: inherit` (repair)

    @property
    def variables(self) -> set[str]:
        return set(_VAR.findall(self.system)) | set(_VAR.findall(self.user))

    def render(self, **values: str) -> LLMRequest:
        """Fill every `{{var}}` in one pass (so `{{…}}` inside paper text is left alone). Missing and
        unused values are errors: a typo must not silently drop the passages."""
        if missing := self.variables - values.keys():
            raise PromptError(f"{self.prompt_id}: no value for {sorted(missing)}")
        if unused := values.keys() - self.variables:
            raise PromptError(f"{self.prompt_id}: unused values {sorted(unused)}")

        def fill(text: str) -> str:
            return _VAR.sub(lambda m: values[m.group(1)], text)

        name = self.schema_name
        return LLMRequest(
            self.prompt_id, self.version, fill(self.system), fill(self.user), schema(name) if name else None, name or ""
        )


def parse(text: str) -> Prompt:
    header = _HEADER.match(text)
    if not header:
        raise PromptError("prompt file must start with a <!-- … --> header")
    fields = dict(
        (k.strip(), v.strip()) for k, sep, v in (line.partition(":") for line in header.group(1).splitlines()) if sep
    )
    for key in ("prompt_id", "version", "output_schema"):
        if not fields.get(key):
            raise PromptError(f"header has no {key}")
    parts = _SECTION.split(text[header.end() :])
    # ["", "System", body, "User", body]
    if [p for p in parts[1::2]] != ["System", "User"]:
        raise PromptError("prompt needs exactly '# System' then '# User'")
    found = re.search(r"schemas/llm/(\w+)\.schema\.json", fields["output_schema"])
    if not found and not fields["output_schema"].startswith("inherit"):
        raise PromptError(f"output_schema doesn't name a schemas/llm file or 'inherit': {fields['output_schema']}")
    return Prompt(
        fields["prompt_id"], fields["version"], parts[2].strip(), parts[4].strip(), found.group(1) if found else None
    )


@cache
def load(prompt_id: str) -> Prompt:
    prompt = parse((PROMPTS_DIR / f"{prompt_id}.md").read_text(encoding="utf-8"))
    if prompt.prompt_id != prompt_id:
        raise PromptError(f"{prompt_id}.md declares prompt_id {prompt.prompt_id}")
    return prompt


@cache
def schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMAS_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))
