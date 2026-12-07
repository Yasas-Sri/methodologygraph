<!--
prompt_id: extract_reproducibility
version: 1
used_by: workers/document-worker/src/methodgraph_worker/extraction/reproducibility.py
output_schema: schemas/llm/repro_candidates.schema.json (create in task P5-01)
Receives method + experiments + appendix passages (wider selection than node extraction).
-->

# System

You fill in a reproducibility checklist for a research paper. You report only what the passages state.
"Not found" is a correct and useful answer. A guessed value is a wrong answer.

# User

## Task

For each checklist key below, report whether the passages from "{{paper_title}}" state it.

Keys: `datasets`, `dataset_splits`, `preprocessing`, `model_architecture`, `model_size`, `objective`,
`optimizer`, `learning_rate`, `lr_schedule`, `batch_size`, `training_steps_or_epochs`, `stopping_criterion`,
`random_seeds`, `hardware`, `training_time`, `evaluation_metrics`, `baselines`, `code_availability`,
`data_availability`.

## Rules

1. `status`:
   - `"found"`: the passages fully state it for every model or stage it applies to.
   - `"partial"`: stated for some models or stages but not others, or stated vaguely (e.g. "default parameters").
     Say in `value` what is stated and what is missing.
   - `"not_found"`: not stated anywhere in the passages. `value` must be `null` and `evidence` must be empty.
2. `value` is a short summary in your own words (max 200 characters) of what the paper states. Keep numbers exactly as written.
3. Every `found` or `partial` item needs at least one verbatim `quote` (max 300 characters) with its `passage_id`.
4. Do not treat common defaults as stated. "We use Adam" does not state the learning rate.
5. If the paper says details are in an appendix or in released code that is not among the passages, use `partial` and say so in `value`.

## Passages

{{passages}}

## Output

Return only JSON:

```json
{
  "items": [
    {
      "key": "one of the keys",
      "status": "found | partial | not_found",
      "value": "string or null",
      "evidence": [{"passage_id": "P1", "quote": "verbatim"}]
    }
  ]
}
```

Return exactly one item per key, in the order listed.
