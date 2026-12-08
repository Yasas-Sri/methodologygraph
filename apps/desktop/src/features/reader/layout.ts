// ELK layered layout (architecture.md §9). Positions of children are relative to their
// parent container, which is what React Flow expects for nodes with a parentId.

import type { ELK, ElkExtendedEdge, ElkNode } from "elkjs/lib/elk-api";
import type { GraphView } from "./graphView";

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}
export type LayoutFn = (view: GraphView) => Promise<Map<string, Box>>;

export const LEAF_SIZE = { width: 200, height: 64 };
export const COLLAPSED_STAGE_SIZE = { width: 270, height: 84 };
const ROOT_OPTIONS = {
  "elk.algorithm": "layered",
  "elk.direction": "RIGHT",
  "elk.hierarchyHandling": "INCLUDE_CHILDREN",
  "elk.layered.spacing.nodeNodeBetweenLayers": "64",
  "elk.spacing.nodeNode": "28",
};
const CONTAINER_OPTIONS = { "elk.padding": "[top=48,left=16,bottom=16,right=16]" };

export function toElkGraph(view: GraphView): ElkNode {
  const elkNodes = new Map<string, ElkNode>();
  for (const v of view.nodes) {
    const expanded = v.childCount > 0 && !v.collapsed;
    const size = v.collapsed ? COLLAPSED_STAGE_SIZE : LEAF_SIZE;
    elkNodes.set(
      v.node.id,
      expanded
        ? { id: v.node.id, layoutOptions: CONTAINER_OPTIONS, children: [] }
        : { id: v.node.id, ...size },
    );
  }
  const root: ElkNode = { id: "__root", layoutOptions: ROOT_OPTIONS, children: [] };
  for (const v of view.nodes) {
    const parent = (v.parentId && elkNodes.get(v.parentId)) || root;
    parent.children?.push(elkNodes.get(v.node.id) as ElkNode);
  }
  root.edges = view.edges.map((e): ElkExtendedEdge => ({
    id: e.id,
    sources: [e.source],
    targets: [e.target],
  }));
  return root;
}

export function makeLayout(getElk: () => ELK): LayoutFn {
  return async (view) => {
    const result = await getElk().layout(toElkGraph(view));
    const boxes = new Map<string, Box>();
    const walk = (n: ElkNode) => {
      for (const c of n.children ?? []) {
        boxes.set(c.id, { x: c.x ?? 0, y: c.y ?? 0, width: c.width ?? 0, height: c.height ?? 0 });
        walk(c);
      }
    };
    walk(result);
    return boxes;
  };
}
