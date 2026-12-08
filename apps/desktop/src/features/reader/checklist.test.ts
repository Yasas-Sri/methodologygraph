import { expect, test } from "vitest";
import hyre from "../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import type { Graph } from "../../lib/types/generated/graph";
import { checklistMarkdown, itemLabel, summary } from "./checklist";

const graph = hyre as unknown as Graph;

test("HyRe checklist summary", () => {
  expect(summary(graph.reproducibility)).toBe("7 found · 7 partial · 5 not found");
});

test("labels come from the item label, else the key", () => {
  const [first] = graph.reproducibility;
  if (!first) throw new Error("empty checklist");
  expect(itemLabel(first)).toBe("Datasets");
  expect(itemLabel({ ...first, key: "other", label: "Tokenizer" })).toBe("Tokenizer");
});

test("Copy as Markdown output matches the snapshot", () => {
  expect(checklistMarkdown(graph)).toMatchSnapshot();
});
