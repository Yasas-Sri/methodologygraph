import "@xyflow/react/dist/style.css";
import {
  Background,
  Controls,
  MarkerType,
  Panel,
  ReactFlow,
  ReactFlowProvider,
} from "@xyflow/react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { Graph } from "../../lib/types/generated/graph";
import { workerLayout } from "./elkWorkerLayout";
import { buildView, initialCollapsed, type GraphView } from "./graphView";
import type { Box, LayoutFn } from "./layout";
import { MethodEdge, type MethodFlowEdge } from "./MethodEdge";
import { MethodNode, type MethodFlowNode } from "./MethodNode";
import { StageNode, type StageFlowNode } from "./StageNode";

const nodeTypes = { method: MethodNode, stage: StageNode };
const edgeTypes = { method: MethodEdge };

export interface GraphCanvasProps {
  graph: Graph;
  /** Injected in tests (in-thread ELK); defaults to the Web Worker layout. */
  layout?: LayoutFn;
}

export function GraphCanvas(props: GraphCanvasProps) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  );
}

function Canvas({ graph, layout = workerLayout }: GraphCanvasProps) {
  const [collapsed, setCollapsed] = useState(() => initialCollapsed(graph));
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  const [laidOut, setLaidOut] = useState<{ view: GraphView; boxes: Map<string, Box> } | null>(null);
  const view = useMemo(() => buildView(graph, collapsed), [graph, collapsed]);

  useEffect(() => {
    let cancelled = false;
    layout(view).then(
      (boxes) => {
        if (!cancelled) setLaidOut({ view, boxes });
      },
      (err: unknown) => console.error("graph layout failed", err),
    );
    return () => {
      cancelled = true;
    };
  }, [layout, view]);

  const toggle = useCallback((id: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }, []);

  const nodes = useMemo((): (MethodFlowNode | StageFlowNode)[] => {
    if (!laidOut) return [];
    const depth = (id: string | null): number => {
      const parent = id ? laidOut.view.nodes.find((v) => v.node.id === id) : undefined;
      return parent ? 1 + depth(parent.parentId) : 0;
    };
    // React Flow needs parents before their children.
    return [...laidOut.view.nodes]
      .sort((a, b) => depth(a.parentId) - depth(b.parentId))
      .map((v) => {
        const box = laidOut.boxes.get(v.node.id) ?? { x: 0, y: 0, width: 200, height: 64 };
        const base = {
          id: v.node.id,
          position: { x: box.x, y: box.y },
          width: box.width,
          height: box.height,
          style: { width: box.width, height: box.height },
          ...(v.parentId ? { parentId: v.parentId } : {}),
          draggable: false,
          connectable: false,
        };
        return v.childCount > 0
          ? { ...base, type: "stage" as const, data: { view: v, onToggle: toggle } }
          : { ...base, type: "method" as const, data: { view: v } };
      });
  }, [laidOut, toggle]);

  const edges = useMemo(
    (): MethodFlowEdge[] =>
      (laidOut?.view.edges ?? []).map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        type: "method",
        markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
        data: { view: e, hovered: hoveredEdge === e.id },
      })),
    [laidOut, hoveredEdge],
  );

  const setAll = (collapse: boolean) =>
    setCollapsed(
      collapse
        ? new Set(graph.nodes.filter((n) => n.type === "stage").map((n) => n.id))
        : new Set(),
    );

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      edgeTypes={edgeTypes}
      onEdgeMouseEnter={(_, e) => setHoveredEdge(e.id)}
      onEdgeMouseLeave={() => setHoveredEdge(null)}
      nodesConnectable={false}
      minZoom={0.2}
      forceColorMode="light"
      fitView
      fitViewOptions={{ padding: 0.1 }}
      className="mg-canvas"
    >
      <Background />
      <Controls showInteractive={false} />
      <Panel position="top-left" className="flex gap-2">
        <button
          type="button"
          className="rounded border bg-white px-2 py-1 text-sm"
          onClick={() => setAll(false)}
        >
          Expand all
        </button>
        <button
          type="button"
          className="rounded border bg-white px-2 py-1 text-sm"
          onClick={() => setAll(true)}
        >
          Collapse all
        </button>
      </Panel>
    </ReactFlow>
  );
}
