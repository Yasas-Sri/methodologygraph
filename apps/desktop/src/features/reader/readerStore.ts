import { create } from "zustand";

export type Selection = { kind: "node"; id: string } | { kind: "edge"; ids: string[] } | null;

interface ReaderState {
  selection: Selection;
  /** Evidence the PDF panel should scroll to and highlight (P0-09). */
  focusedEvidenceId: string | null;
  select: (selection: Selection) => void;
  focusEvidence: (id: string) => void;
}

export const useReaderStore = create<ReaderState>((set) => ({
  selection: null,
  focusedEvidenceId: null,
  select: (selection) => set({ selection }),
  focusEvidence: (id) => set({ focusedEvidenceId: id }),
}));
