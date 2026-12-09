// Graph edit operations (docs/architecture.md §6). The UI sends these, never whole graphs.
// Rust is the authority that applies, validates and persists them; applyEditOps() is the
// in-memory equivalent used by MockBackend and, later, for optimistic UI updates.

import type { Edge, Evidence, Graph, Node, ReviewStatus } from "../types/generated/graph";

export type EditOp =
  | { op: "add_node"; node: Node }
  | { op: "update_node"; id: string; patch: Partial<Omit<Node, "id">> }
  | { op: "delete_node"; id: string } // also deletes incident edges
  | { op: "add_edge"; edge: Edge }
  | { op: "update_edge"; id: string; patch: Partial<Omit<Edge, "id">> }
  | { op: "delete_edge"; id: string }
  | { op: "set_review_status"; ids: string[]; status: ReviewStatus }
  | { op: "attach_evidence"; target_id: string; evidence: Evidence }
  | {
      op: "set_layout";
      positions: Record<string, { x: number; y: number }>;
      collapsed?: string[];
    };

function find<T extends { id: string }>(items: T[], id: string, kind: string): T {
  const item = items.find((i) => i.id === id);
  if (!item) throw new Error(`${kind} '${id}' not found`);
  return item;
}

/** Content changes mark an item `edited` unless the patch sets review_status itself (as Rust). */
function patchItem<T extends { review_status: ReviewStatus }>(item: T, patch: Partial<T>): void {
  const before = JSON.stringify(item);
  Object.assign(item, patch);
  if (patch.review_status === undefined && JSON.stringify(item) !== before) {
    item.review_status = "edited";
  }
}

/** Apply a batch atomically: returns a new graph, or throws and leaves `graph` untouched. */
export function applyEditOps(graph: Graph, ops: EditOp[]): Graph {
  const g = structuredClone(graph);
  for (const op of ops) {
    switch (op.op) {
      case "add_node":
        g.nodes.push({ ...op.node, provenance: "user_added", extraction_run_id: null });
        break;
      case "update_node":
        patchItem(find(g.nodes, op.id, "node"), op.patch);
        break;
      case "delete_node":
        find(g.nodes, op.id, "node");
        g.nodes = g.nodes.filter((n) => n.id !== op.id);
        g.edges = g.edges.filter((e) => e.source !== op.id && e.target !== op.id);
        break;
      case "add_edge":
        g.edges.push({ ...op.edge, provenance: "user_added", extraction_run_id: null });
        break;
      case "update_edge":
        patchItem(find(g.edges, op.id, "edge"), op.patch);
        break;
      case "delete_edge":
        find(g.edges, op.id, "edge");
        g.edges = g.edges.filter((e) => e.id !== op.id);
        break;
      case "set_review_status":
        for (const id of op.ids) {
          const item = g.nodes.find((n) => n.id === id) ?? g.edges.find((e) => e.id === id);
          if (!item) throw new Error(`item '${id}' not found`);
          item.review_status = op.status;
        }
        break;
      case "attach_evidence": {
        const target =
          g.nodes.find((n) => n.id === op.target_id) ?? g.edges.find((e) => e.id === op.target_id);
        if (!target) throw new Error(`item '${op.target_id}' not found`);
        g.evidence.push(op.evidence);
        target.evidence_ids.push(op.evidence.id);
        target.review_status = "edited";
        break;
      }
      case "set_layout":
        g.layout = {
          positions: op.positions,
          collapsed: op.collapsed ?? g.layout?.collapsed ?? [],
        };
        break;
    }
  }
  return g;
}
