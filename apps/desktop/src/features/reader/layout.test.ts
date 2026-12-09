// P0-13 acceptance: edge labels never overlap node boxes, and stages read left to right in the
// paper's order. Checked on ELK's output (in-thread ELK), both sample papers.
import { describe, expect, test } from "vitest";
import hyre from "../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import kestrel from "../../../../../fixtures/expected-graphs/kestrel-sample.graph.json";
import type { Graph } from "../../lib/types/generated/graph";
import { syncLayout } from "../../test/syncLayout";
import { buildView, type GraphView, initialCollapsed } from "./graphView";
import type { Box, Layout } from "./layout";

const papers = { hyre: hyre as unknown as Graph, kestrel: kestrel as unknown as Graph };
const HEADER = 40; // an expanded stage's header bar

/** Node boxes in absolute coordinates (ELK gives them relative to the parent). */
function absolute(view: GraphView, { boxes }: Layout): Map<string, Box & { container: boolean }> {
  const out = new Map<string, Box & { container: boolean }>();
  const place = (id: string): Box => {
    const b = boxes.get(id) as Box;
    const v = view.nodes.find((n) => n.node.id === id);
    const parent = v?.parentId ? place(v.parentId) : { x: 0, y: 0 };
    return { ...b, x: b.x + parent.x, y: b.y + parent.y };
  };
  for (const v of view.nodes) {
    out.set(v.node.id, { ...place(v.node.id), container: v.childCount > 0 && !v.collapsed });
  }
  return out;
}

const overlaps = (a: Box, b: Box) =>
  a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y;

describe.each(Object.entries(papers))("%s layout", (_, graph) => {
  test.each([
    ["all stages expanded", new Set<string>()],
    ["initial (collapsed) view", initialCollapsed(graph)],
  ])("no edge label overlaps a node: %s", async (_label, collapsed) => {
    const view = buildView(graph, collapsed);
    const layout = await syncLayout(view);
    const nodes = absolute(view, layout);
    const labelled = view.edges.filter((e) => layout.edges.get(e.id)?.label);
    expect(labelled.length).toBeGreaterThan(0);
    for (const e of labelled) {
      const label = layout.edges.get(e.id)?.label as Box;
      for (const [id, n] of nodes) {
        // Inside an expanded stage, a label may sit in the body but not on the header bar.
        const solid = n.container ? { ...n, height: HEADER } : n;
        expect(overlaps(label, solid), `label of ${e.id} overlaps ${id}`).toBe(false);
      }
    }
  });
});

test.each([
  ["hyre", ["stage_retrieval", "stage_rerank", "stage_reading"]],
  ["kestrel", ["stage_frontend", "stage_pretrain", "stage_finetune", "stage_fewshot"]],
] as const)("%s stages read left to right in the paper's order", async (paper, order) => {
  const graph = papers[paper];
  for (const collapsed of [initialCollapsed(graph), new Set<string>()]) {
    const view = buildView(graph, collapsed);
    const nodes = absolute(view, await syncLayout(view));
    const xs = order.map((id) => nodes.get(id)?.x ?? NaN);
    expect(xs).toEqual([...xs].sort((a, b) => a - b));
  }
});
