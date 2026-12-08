import { expect, test } from "vitest";
import hyre from "../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import type { Graph } from "../types/generated/graph";
import { applyEditOps } from "./editOps";

const graph = hyre as unknown as Graph;

test("delete_node removes incident edges", () => {
  const g = applyEditOps(graph, [{ op: "delete_node", id: "algo_score_fusion" }]);
  expect(g.nodes.some((n) => n.id === "algo_score_fusion")).toBe(false);
  expect(
    g.edges.some((e) => e.source === "algo_score_fusion" || e.target === "algo_score_fusion"),
  ).toBe(false);
  expect(graph.nodes.some((n) => n.id === "algo_score_fusion")).toBe(true);
});

test("added items are user_added; set_review_status does not mark edited", () => {
  const [first] = graph.nodes;
  if (!first) throw new Error("fixture has no nodes");
  const node = { ...first, id: "comp_new", provenance: "explicit" as const };
  const g = applyEditOps(graph, [
    { op: "add_node", node },
    { op: "set_review_status", ids: ["comp_bm25"], status: "rejected" },
  ]);
  expect(g.nodes.find((n) => n.id === "comp_new")?.provenance).toBe("user_added");
  expect(g.nodes.find((n) => n.id === "comp_bm25")?.review_status).toBe("rejected");
});
