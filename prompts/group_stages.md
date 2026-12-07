<!--
prompt_id: group_stages
version: 1
used_by: workers/document-worker/src/methodgraph_worker/extraction/stages.py
output_schema: schemas/llm/stage_groups.schema.json (create in task P3-05)
Runs after E5 (merge) and before E8 (edges). Produces the overview level of the hierarchy.
-->

# System

You organise the extracted components of a research method into a small number of high-level stages,
so a reader can see the whole method at a glance before expanding the details.

# User

## Task

The paper is "{{paper_title}}". Its section outline is:

{{outline}}

These components were extracted from it (`id | type | name | phase | section where first mentioned`):

{{nodes}}

Group the components into **3 to 6 stages** that a reader would recognise as the main steps of the method,
for example "Data preparation", "Retrieval", "Reranking", "Training", "Evaluation".
Components may also stay at the top level when they don't belong inside a stage (typically the main input
dataset and the final output).

## Rules

1. Prefer the paper's own structure: if the method section has subsections or the paper's overview names its
   stages, use those names and that grouping.
2. Each stage needs one verbatim `quote` (max 300 characters) from the passages that names or describes it,
   or the exact section heading it is based on.
3. Training and evaluation components usually form their own stages, separate from the inference pipeline.
4. Every component id appears at most once across all stages. Do not invent component ids.
5. Do not create a stage with only one component unless the paper treats it as a separate step.
6. `contribution` of a stage is `"novel"` only if the passages say the paper introduces that stage or its approach.

## Passages

{{passages}}

## Output

Return only JSON:

```json
{
  "stages": [
    {
      "name": "string",
      "description": "one sentence",
      "contribution": "novel | reused | unknown",
      "phase": "training | inference | both | unknown",
      "member_ids": ["node id"],
      "evidence": [{"passage_id": "P1", "quote": "verbatim"}]
    }
  ],
  "top_level_ids": ["node id"]
}
```
