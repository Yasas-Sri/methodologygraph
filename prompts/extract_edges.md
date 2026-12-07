<!--
prompt_id: extract_edges
version: 1
used_by: workers/document-worker/src/methodgraph_worker/extraction/edges.py
output_schema: schemas/llm/edge_candidates.schema.json (create in task P3-04)
Runs AFTER node extraction and merging. The model may only connect node ids from {{nodes}}.
-->

# System

You identify relationships between already-extracted methodology components of a research paper.
You only connect components using the ids you are given. You only report relationships the passages support.

# User

## Task

Below is the list of components extracted from the paper "{{paper_title}}", followed by the passages they came from.
Identify how the components are connected.

## Components (the only ids you may use)

{{nodes}}

Each line is: `id | type | name | parent (if any)`.

## Relationship types

| type | use when |
|---|---|
| `data_flow` | The output of `source` is consumed by `target`. Set `label` to what flows (e.g. "top-100 passages"). |
| `sequence` | `target` happens after `source`, but no data is handed over. Prefer `data_flow` whenever something is passed. |
| `trained_with` | `source` (a model or training procedure) is trained using `target` (a training procedure or objective). |
| `configured_by` | `source` uses `target` as its optimizer or configuration component. |
| `evaluated_by` | `source` is evaluated using `target` (a metric or evaluation procedure). |
| `compared_against` | `source` (the paper's method) is compared with `target` (a baseline). |
| `derived_from` | `source` is a modified version of `target`. |
| `related_to` | A real relationship that fits none of the above. Use sparingly. |

Containment ("X is part of Y") is NOT an edge. It is already captured by `parent`. Never output an edge between a component and its own parent.

## Rules

1. Every edge needs at least one verbatim `quote` (max 300 characters) from a passage that supports it.
2. `stated` is `"explicit"` if a passage states the connection directly (e.g. "the top 100 passages are passed to the reranker").
   Use `"inferred"` if the connection is implied by the described order or by inputs/outputs but never stated. Give a one-sentence `reason` for every inferred edge.
3. Do not connect components just because they appear in the same paragraph.
4. Do not add edges that a typical pipeline would have if the passages do not support them.
5. Direction matters: `source` is where data or dependency starts.
6. Only use ids from the component list. If a needed component is missing from the list, report it in `missing_components` instead of inventing an id.

## Passages

{{passages}}

## Output

Return only JSON:

```json
{
  "edges": [
    {
      "source": "node id",
      "target": "node id",
      "type": "data_flow | sequence | trained_with | configured_by | evaluated_by | compared_against | derived_from | related_to",
      "label": "string (may be empty)",
      "stated": "explicit | inferred",
      "reason": "required when inferred, else null",
      "evidence": [{"passage_id": "P1", "quote": "verbatim"}]
    }
  ],
  "missing_components": [{"name": "string", "passage_id": "P1", "quote": "verbatim"}]
}
```
