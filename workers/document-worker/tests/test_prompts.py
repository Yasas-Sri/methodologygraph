"""P3-02: each prompt's OUTPUT example matches its schema; prompt parsing and rendering."""

from __future__ import annotations

import json
import re
from typing import Any

import jsonschema
import pytest

from methodgraph_worker import prompts
from methodgraph_worker.prompts import PromptError

PROMPT_IDS = ["extract_nodes", "extract_edges", "group_stages", "extract_reproducibility"]


def output_example(prompt_id: str) -> Any:
    text = (prompts.PROMPTS_DIR / f"{prompt_id}.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)```", text.split("## Output", 1)[1], re.S)
    assert len(blocks) == 1, "one JSON block in the OUTPUT section"
    return json.loads(blocks[0])


def resolve(value: Any, schema: dict[str, Any], path: str = "$") -> Any:
    """The prompts show shapes, not values: `"a | b | c"` stands for an enum, and a free-text
    placeholder in an enum slot (`"one of the allowed types"`) for one of the values the prompt
    lists. Check `a | b | c` names exactly the schema's enum, then put a real value in."""
    if isinstance(value, dict):
        props = schema.get("properties", {})  # unknown keys stay, so validation reports them
        return {k: resolve(v, props[k], f"{path}.{k}") if k in props else v for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, schema["items"], f"{path}[]") for v in value]
    if isinstance(value, str) and "enum" in schema:
        if " | " in value:
            assert value.split(" | ") == schema["enum"], f"{path}: prompt lists {value!r}, schema {schema['enum']}"
        return schema["enum"][0]
    return value


@pytest.mark.parametrize("prompt_id", PROMPT_IDS)
def test_output_example_validates_against_its_schema(prompt_id: str) -> None:
    prompt = prompts.load(prompt_id)
    schema = prompts.schema(prompt.schema_name)
    jsonschema.Draft202012Validator.check_schema(schema)
    example = resolve(output_example(prompt_id), schema)
    if prompt_id == "group_stages":  # the example shows one stage; the prompt asks for 3 to 6
        example["stages"] *= 3
    if prompt_id == "extract_reproducibility":  # one item per key, in the order listed
        keys = schema["properties"]["items"]["items"]["properties"]["key"]["enum"]
        example["items"] = [{**example["items"][0], "key": k} for k in keys]
    jsonschema.validate(example, schema, cls=jsonschema.Draft202012Validator)


def listed(prompt_id: str, heading_or_label: str) -> list[str]:
    """Backticked names after a heading or label, up to the next blank-line paragraph."""
    text = (prompts.PROMPTS_DIR / f"{prompt_id}.md").read_text(encoding="utf-8")
    after = text.split(heading_or_label, 1)[1].lstrip("\n")
    return re.findall(r"`(\w+)`", after.split("\n\n", 1)[0])


def test_enums_match_the_lists_in_the_prompts() -> None:
    nodes = prompts.schema("node_candidates")["properties"]["candidates"]["items"]["properties"]
    assert nodes["type"]["enum"] == listed("extract_nodes", "## Allowed types")
    repro = prompts.schema("repro_candidates")["properties"]["items"]["items"]["properties"]
    assert repro["key"]["enum"] == listed("extract_reproducibility", "Keys:")
    edges = prompts.schema("edge_candidates")["properties"]["edges"]["items"]["properties"]
    table = (
        (prompts.PROMPTS_DIR / "extract_edges.md").read_text().split("## Relationship types")[1].split("## Rules")[0]
    )
    assert edges["type"]["enum"] == re.findall(r"^\| `(\w+)` \|", table, re.M)


def test_schemas_are_strict() -> None:
    """Every object closed and every property required, as structured-output modes expect."""

    def walk(s: Any, path: str) -> None:
        if isinstance(s, dict):
            if s.get("type") == "object":
                assert s.get("additionalProperties") is False, path
                assert set(s["required"]) == set(s["properties"]), path
            for k, v in s.items():
                walk(v, f"{path}.{k}")
        elif isinstance(s, list):
            for v in s:
                walk(v, path)

    for p in PROMPT_IDS:
        walk(prompts.schema(prompts.load(p).schema_name), p)


# ---- parsing and rendering ------------------------------------------------------------------------

SAMPLE = """<!--
prompt_id: sample
version: 3
output_schema: schemas/llm/node_candidates.schema.json
-->

# System

You are {{role}}.

# User

Paper "{{paper_title}}".

{{passages}}
"""


def test_parse_header_and_sections() -> None:
    p = prompts.parse(SAMPLE)
    assert (p.prompt_id, p.version, p.schema_name) == ("sample", "3", "node_candidates")
    assert p.system == "You are {{role}}."
    assert p.user.startswith('Paper "{{paper_title}}".')
    assert p.variables == {"role", "paper_title", "passages"}


def test_render_fills_every_slot_once() -> None:
    passages = "[P1] We write {{role}} and {{passages}} literally."
    req = prompts.parse(SAMPLE).render(role="careful", paper_title="HyRe", passages=passages)
    assert req.system == "You are careful."
    assert req.user == f'Paper "HyRe".\n\n{passages}', "paper text is not expanded again"
    assert (req.prompt_id, req.prompt_version, req.schema_name) == ("sample", "3", "node_candidates")
    assert req.schema == prompts.schema("node_candidates")


def test_render_rejects_missing_and_unused_values() -> None:
    p = prompts.parse(SAMPLE)
    with pytest.raises(PromptError, match=r"no value for \['passages'\]"):
        p.render(role="r", paper_title="t")
    with pytest.raises(PromptError, match=r"unused values \['pasages'\]"):
        p.render(role="r", paper_title="t", passages="x", pasages="x")


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("# System\nx\n# User\ny", "header"),
        (SAMPLE.replace("version: 3\n", ""), "version"),
        (SAMPLE.replace("# User", "# Users"), "System' then '# User"),
        (SAMPLE.replace("schemas/llm/node_candidates.schema.json", "TBD"), "output_schema"),
    ],
)
def test_parse_errors(text: str, error: str) -> None:
    with pytest.raises(PromptError, match=re.escape(error)):
        prompts.parse(text)


@pytest.mark.parametrize("prompt_id", PROMPT_IDS)
def test_real_prompts_render(prompt_id: str) -> None:
    p = prompts.load(prompt_id)
    req = p.render(**{v: f"<{v}>" for v in p.variables})
    assert "{{" not in req.system + req.user
    assert "<passages>" in req.user and "<passages>" not in req.system  # paper text only in the slot
