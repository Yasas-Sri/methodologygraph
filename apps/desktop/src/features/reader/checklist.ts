// Reproducibility checklist helpers (docs/ui-spec.md §6, graph-schema.md §5).
import type { Graph } from "../../lib/types/generated/graph";

export type ChecklistItem = Graph["reproducibility"][number];

const LABELS: Record<ChecklistItem["key"], string> = {
  datasets: "Datasets",
  dataset_splits: "Dataset splits",
  preprocessing: "Preprocessing",
  model_architecture: "Model architecture",
  model_size: "Model size",
  objective: "Objective",
  optimizer: "Optimizer",
  learning_rate: "Learning rate",
  lr_schedule: "LR schedule",
  batch_size: "Batch size",
  training_steps_or_epochs: "Training steps / epochs",
  stopping_criterion: "Stopping criterion",
  random_seeds: "Random seeds",
  hardware: "Hardware",
  training_time: "Training time",
  evaluation_metrics: "Evaluation metrics",
  baselines: "Baselines",
  code_availability: "Code availability",
  data_availability: "Data availability",
  other: "Other",
};

export const STATUS_MARK: Record<ChecklistItem["status"], string> = {
  found: "✓ found",
  partial: "◐ partial",
  not_found: "✗ not found",
};

export const itemLabel = (c: ChecklistItem) => c.label ?? LABELS[c.key];

export function summary(items: readonly ChecklistItem[]): string {
  const n = (s: ChecklistItem["status"]) => items.filter((c) => c.status === s).length;
  return `${n("found")} found · ${n("partial")} partial · ${n("not_found")} not found`;
}

const cell = (s: string) => s.replace(/\|/g, "\\|").replace(/\s+/g, " ").trim();

/** "Copy as Markdown": the checklist as a table, with evidence pages, for notes or issues. */
export function checklistMarkdown(graph: Graph): string {
  const page = new Map(graph.evidence.map((e) => [e.id, e.page]));
  const rows = graph.reproducibility.map((c) => {
    const pages = [
      ...new Set(c.evidence_ids.map((id) => page.get(id)).filter((p) => p != null)),
    ].sort((a, b) => a - b);
    const where = pages.length > 0 ? `p. ${pages.join(", ")}` : "";
    return `| ${cell(itemLabel(c))} | ${STATUS_MARK[c.status]} | ${cell(c.value ?? "")} | ${where} |`;
  });
  return [
    `## Reproducibility: ${cell(graph.paper.title)}`,
    "",
    summary(graph.reproducibility),
    "",
    "| Item | Status | Value | Evidence |",
    "|---|---|---|---|",
    ...rows,
    "",
  ].join("\n");
}
