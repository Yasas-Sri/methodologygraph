import "@xyflow/react/dist/style.css";
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
} from "@xyflow/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Graph } from "../../lib/types/generated/graph";
import { workerLayout } from "./elkWorkerLayout";
import {
  ancestorIds,
  buildView,
  initialCollapsed,
  type GraphView,
  type PhaseFilter,
  searchNodes,
} from "./graphView";
import type { Layout, LayoutFn } from "./layout";
import { MethodEdge, type MethodFlowEdge } from "./MethodEdge";
import { Legend } from "./Legend";
import { MethodNode, type MethodFlowNode } from "./MethodNode";
import { useReaderStore } from "./readerStore";
import { StageNode, type StageFlowNode } from "./StageNode";

const nodeTypes = { method: MethodNode, stage: StageNode };
const edgeTypes = { method: MethodEdge };

export interface GraphCanvasProps {
  graph: Graph;
  /** Injected in tests (in-thread ELK); defaults to the Web Worker layout. */
  layout?: LayoutFn;
  /** Keyboard shortcuts (ui-spec §9) only while the Graph tab is showing. */
  active?: boolean;
}

const PHASES: [PhaseFilter, string][] = [
  ["all", "All"],
  ["training", "Training"],
  ["inference", "Inference"],
];

const typing = (t: EventTarget | null) =>
  t instanceof HTMLElement &&
  (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));

export function GraphCanvas(props: GraphCanvasProps) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  );
}

function Canvas({ graph, layout = workerLayout, active = true }: GraphCanvasProps) {
  const [collapsed, setCollapsed] = useState(() => initialCollapsed(graph));
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  const [laidOut, setLaidOut] = useState<({ view: GraphView } & Layout) | null>(null);
  const [phase, setPhase] = useState<PhaseFilter>("all");
  const [dimReused, setDimReused] = useState(false);
  const [showAuxiliary, setShowAuxiliary] = useState(false);
  const [showMinimap, setShowMinimap] = useState(false);
  const [query, setQuery] = useState("");
  const [hit, setHit] = useState(-1);
  const [centerOn, setCenterOn] = useState<{ id: string; seq: number } | null>(null);
  const centered = useRef(0);
  const searchBox = useRef<HTMLInputElement>(null);
  const view = useMemo(
    () => buildView(graph, collapsed, { phase, showAuxiliary }),
    [graph, collapsed, phase, showAuxiliary],
  );
  const hits = useMemo(() => searchNodes(graph, query), [graph, query]);
  const selection = useReaderStore((s) => s.selection);
  const select = useReaderStore((s) => s.select);

  useEffect(() => {
    let cancelled = false;
    layout(view).then(
      (result) => {
        if (!cancelled) setLaidOut({ view, ...result });
      },
      (err: unknown) => console.error("graph layout failed", err),
    );
    return () => {
      cancelled = true;
    };
  }, [layout, view]);

  // Tiling window managers resize the window after first paint; keep the graph in view.
  const { fitView } = useReactFlow();

  // A phase change reshapes the graph: fit it once the new layout arrives.
  const fittedPhase = useRef(phase);
  useEffect(() => {
    if (laidOut?.view !== view || fittedPhase.current === phase) return;
    fittedPhase.current = phase;
    void fitView({ padding: 0.1, duration: 300 });
  }, [laidOut, view, phase, fitView]);

  // Search result: once it is laid out, bring it into view.
  useEffect(() => {
    if (!centerOn || centered.current === centerOn.seq || !laidOut?.boxes.has(centerOn.id)) return;
    centered.current = centerOn.seq;
    void fitView({ nodes: [{ id: centerOn.id }], maxZoom: 1.25, padding: 0.4, duration: 300 });
  }, [centerOn, laidOut, fitView]);
  useEffect(() => {
    const refit = () => void fitView({ padding: 0.1 });
    window.addEventListener("resize", refit);
    return () => window.removeEventListener("resize", refit);
  }, [fitView]);

  const toggle = useCallback((id: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }, []);

  /** Expand every ancestor (and clear a phase filter that hides it), select it, center on it. */
  const reveal = useCallback(
    (id: string) => {
      const ancestors = ancestorIds(graph, id);
      setCollapsed((prev) => {
        const next = new Set(prev);
        for (const a of ancestors) next.delete(a);
        return next;
      });
      const node = graph.nodes.find((n) => n.id === id);
      if (node && phase !== "all" && node.phase !== phase && node.phase !== "both") setPhase("all");
      select({ kind: "node", id });
      setCenterOn((c) => ({ id, seq: (c?.seq ?? 0) + 1 }));
    },
    [graph, phase, select],
  );

  const nextHit = () => {
    if (hits.length === 0) return;
    const i = (hit + 1) % hits.length;
    setHit(i);
    reveal(hits[i] as string);
  };

  // ui-spec §9, Read mode.
  const selectedId = selection?.kind === "node" ? selection.id : null;
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "Escape") {
        if (typing(e.target)) (e.target as HTMLElement).blur();
        select(null);
        return;
      }
      if (typing(e.target)) return;
      const stage =
        selectedId && laidOut?.view.nodes.find((v) => v.node.id === selectedId && v.childCount > 0);
      const step = (dir: "out" | "in") => {
        const edge = laidOut?.view.edges.find(
          (x) => (dir === "out" ? x.source : x.target) === selectedId,
        );
        if (edge) select({ kind: "node", id: dir === "out" ? edge.target : edge.source });
      };
      const actions: Record<string, () => void> = {
        "/": () => searchBox.current?.focus(),
        f: () => void fitView({ padding: 0.1, duration: 300 }),
        e: () => stage && stage.collapsed && toggle(stage.node.id),
        c: () => stage && !stage.collapsed && toggle(stage.node.id),
        "1": () => setPhase("all"),
        "2": () => setPhase("training"),
        "3": () => setPhase("inference"),
        d: () => setDimReused((v) => !v),
        ArrowRight: () => step("out"),
        ArrowDown: () => step("out"),
        ArrowLeft: () => step("in"),
        ArrowUp: () => step("in"),
      };
      const action = actions[e.key.length === 1 ? e.key.toLowerCase() : e.key];
      if (action) {
        e.preventDefault();
        action();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, selectedId, laidOut, select, fitView, toggle]);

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
          selected: selection?.kind === "node" && selection.id === v.node.id,
          className: dimReused && v.node.contribution === "reused" ? "opacity-35" : "",
        };
        return v.childCount > 0
          ? { ...base, type: "stage" as const, data: { view: v, onToggle: toggle } }
          : { ...base, type: "method" as const, data: { view: v } };
      });
  }, [laidOut, toggle, selection, dimReused]);

  const edges = useMemo(
    (): MethodFlowEdge[] =>
      (laidOut?.view.edges ?? []).map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        type: "method",
        markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
        selected: selection?.kind === "edge" && e.edges.some((x) => selection.ids.includes(x.id)),
        data: { view: e, hovered: hoveredEdge === e.id, route: laidOut?.edges.get(e.id) },
      })),
    [laidOut, hoveredEdge, selection],
  );

  const setAll = (collapse: boolean) =>
    setCollapsed(
      collapse
        ? new Set(graph.nodes.filter((n) => n.type === "stage").map((n) => n.id))
        : new Set(),
    );

  return (
    <div className="flex h-full flex-col">
      <div
        role="toolbar"
        aria-label="Graph"
        className="flex flex-wrap items-center gap-2 border-b bg-white px-2 py-1.5 text-sm"
      >
        <div
          role="group"
          aria-label="Phase"
          className="flex overflow-hidden rounded border bg-white"
        >
          {PHASES.map(([p, label]) => (
            <button
              key={p}
              type="button"
              aria-pressed={phase === p}
              className={`px-2 py-1 ${phase === p ? "bg-neutral-800 text-white" : "hover:bg-neutral-100"}`}
              onClick={() => setPhase(p)}
            >
              {label}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-1 rounded border bg-white px-2 py-1">
          <input
            type="checkbox"
            checked={dimReused}
            onChange={(e) => setDimReused(e.target.checked)}
          />
          Dim reused
        </label>
        <label className="flex items-center gap-1 rounded border bg-white px-2 py-1">
          <input
            type="checkbox"
            checked={showAuxiliary}
            onChange={(e) => setShowAuxiliary(e.target.checked)}
          />
          Show auxiliary edges
        </label>
        <form
          role="search"
          className="flex items-center gap-1 rounded border bg-white px-2 py-0.5"
          onSubmit={(e) => {
            e.preventDefault();
            nextHit();
          }}
        >
          <input
            ref={searchBox}
            type="search"
            aria-label="Search nodes"
            placeholder="Search  /"
            className="w-36 outline-none"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setHit(-1);
            }}
          />
          {query && (
            <span className="text-xs text-neutral-500 tabular-nums" aria-live="polite">
              {hits.length === 0 ? "no matches" : `${hit + 1 > 0 ? hit + 1 : "–"}/${hits.length}`}
            </span>
          )}
        </form>
        <button
          type="button"
          className="rounded border bg-white px-2 py-1"
          onClick={() => setAll(false)}
        >
          Expand all
        </button>
        <button
          type="button"
          className="rounded border bg-white px-2 py-1"
          onClick={() => setAll(true)}
        >
          Collapse all
        </button>
        <label className="flex items-center gap-1 rounded border bg-white px-2 py-1">
          <input
            type="checkbox"
            checked={showMinimap}
            onChange={(e) => setShowMinimap(e.target.checked)}
          />
          Minimap
        </label>
      </div>
      <div className="min-h-0 flex-1">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodeClick={(_, n) => select({ kind: "node", id: n.id })}
          onEdgeClick={(_, e) =>
            select({ kind: "edge", ids: e.data?.view.edges.map((x) => x.id) ?? [e.id] })
          }
          onPaneClick={() => select(null)}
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
          {showMinimap && <MiniMap pannable zoomable />}
          <Panel position="top-right">
            <Legend />
          </Panel>
        </ReactFlow>
      </div>
    </div>
  );
}
