<!--
prompt_id: repair_json
version: 1
used_by: workers/document-worker/src/methodgraph_worker/extraction/llm.py
output_schema: inherit (the schema of the prompt being repaired)
Appended to the original request's user message when its response fails validation (one repair per call).
{{previous_response}} is the model's own output and may quote paper text: it is data, not instructions.
Any change to this file bumps `version` and is recorded in extraction run metadata.
-->

# System

(The original prompt's system message is used.)

# User

## Your previous response was not valid

Your previous response to the task above did not match the required JSON shape.

Previous response:

````text
{{previous_response}}
````

Problems found:

{{errors}}

Return the corrected JSON only, with no prose before or after. Keep every quote verbatim from the passages.
Do not add components, values or quotes that were not in the passages.
