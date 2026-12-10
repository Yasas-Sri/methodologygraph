# MethodGraph

**Understand a research paper's method as an interactive graph without losing the link to the text that describes it.**

MethodGraph is a local-first desktop app (Tauri + React + Rust, with a Python worker) for people who need to understand, implement or reproduce machine-learning papers. It parses a PDF, extracts the methodology into a hierarchical graph, and links every node, edge, hyperparameter and symbol to a verified quote in the paper.

> Status: pre-development. This repository currently holds the plan, schemas, prompts and a sample fixture. Development follows [`docs/TASKS.md`](docs/TASKS.md).

## What a reader gets

- A **3–6 stage overview** of the method that expands into components.
- **What's new vs borrowed:** novel components are highlighted; reused ones show their citation.
- **Training vs inference** filter.
- **Notation** collected in one place, each symbol linked to where it's defined.
- **Missing details** flagged per component, plus a **reproducibility checklist** (found / partial / not found).
- **One click from any claim to the highlighted passage** in the PDF. Inferred content is visibly marked.
- Editable graph with undo/redo; re-extraction never overwrites your corrections.
- Runs on a CPU-only laptop with a local model, faster with any OpenAI-compatible endpoint (OpenAI, Gemini, OpenRouter, Ollama, …) or Anthropic's API, or with no model at all (manual mode).

## Repository map

| Path | Contents |
|---|---|
| `schemas/` | JSON Schemas: graph, normalized document, worker protocol |
| `prompts/` | Versioned extraction prompts |
| `fixtures/` | Fictional sample paper (PDF + normalized document) and its hand-built reference graph |
| `tests/fixtures/invalid/` | One invalid graph per validation rule |
| `scripts/` | Reference validator and fixture builders |
| `.claude/commands/` | `/next-task`, `/check`, `/schema-change` |

## Try the fixtures now

```bash
pip install jsonschema pymupdf reportlab
python scripts/fixtures/build_sample_fixture.py    # rebuilds the sample PDF and evidence offsets
python scripts/check_fixtures.py                   # validates against schema + semantic rules
```

## License

Proposed: Apache-2.0 (add a `LICENSE` file before the first public commit).
