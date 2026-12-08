import { create } from "zustand";
import type { Graph } from "../../lib/types/generated/graph";

export type Selection = { kind: "node"; id: string } | { kind: "edge"; ids: string[] } | null;

/** How the PDF panel placed the focused evidence (ui-spec §5 steps 3–5). */
export type Located = "found" | "approximate" | "unknown";

interface ReaderState {
  selection: Selection;
  /** Evidence the PDF panel scrolls to and highlights. */
  focusedEvidenceId: string | null;
  /** Bumped on every focus request, so clicking the same card again re-scrolls. */
  focusSeq: number;
  located: Located | null;
  select: (selection: Selection) => void;
  focusEvidence: (id: string) => void;
  setLocated: (located: Located) => void;
}

export const useReaderStore = create<ReaderState>((set) => ({
  selection: null,
  focusedEvidenceId: null,
  focusSeq: 0,
  located: null,
  select: (selection) => set({ selection }),
  focusEvidence: (id) =>
    set((s) => ({ focusedEvidenceId: id, focusSeq: s.focusSeq + 1, located: null })),
  setLocated: (located) => set({ located }),
}));

/** What owns a piece of evidence: the first node citing it (directly, via an attribute or notation), else its edges. */
export function ownerOf(graph: Graph, evidenceId: string): Selection {
  const node = graph.nodes.find(
    (n) =>
      n.evidence_ids.includes(evidenceId) ||
      n.attributes.some((a) => a.evidence_ids.includes(evidenceId)) ||
      n.notation.some((s) => s.evidence_ids.includes(evidenceId)),
  );
  if (node) return { kind: "node", id: node.id };
  const edges = graph.edges.filter((e) => e.evidence_ids.includes(evidenceId)).map((e) => e.id);
  return edges.length > 0 ? { kind: "edge", ids: edges } : null;
}
