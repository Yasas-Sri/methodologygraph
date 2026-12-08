import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, test } from "vitest";
import hyre from "../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import type { Graph } from "../../lib/types/generated/graph";
import { Inspector } from "./Inspector";
import { useReaderStore } from "./readerStore";

const graph = hyre as unknown as Graph;
const quote = (id: string) => graph.evidence.find((e) => e.id === id)?.quote ?? "";

beforeEach(() => useReaderStore.setState({ selection: null, focusedEvidenceId: null }));

describe("Inspector", () => {
  test("algo_score_fusion: λ = 0.3 with its quote, 2 notation entries, 3 evidence cards", () => {
    render(<Inspector graph={graph} selection={{ kind: "node", id: "algo_score_fusion" }} />);

    const attrs = screen.getByRole("region", { name: "Attributes" });
    const row = within(attrs).getByRole("row");
    expect(row).toHaveTextContent("λ");
    expect(row).toHaveTextContent("= 0.3");
    expect(row).toHaveAttribute("title", `“${quote("ev_07")}”`);

    expect(screen.getAllByTestId("notation-row")).toHaveLength(2);
    expect(screen.getAllByTestId("evidence-card")).toHaveLength(3);
    expect(screen.getByText("novel ★")).toBeInTheDocument();
  });

  test("model_reranker shows 2 missing details", () => {
    render(<Inspector graph={graph} selection={{ kind: "node", id: "model_reranker" }} />);
    const rows = screen.getAllByTestId("missing-row");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("base encoder");
  });

  test("evidence cards and links focus their evidence", () => {
    render(<Inspector graph={graph} selection={{ kind: "node", id: "algo_score_fusion" }} />);
    fireEvent.click(screen.getAllByTestId("evidence-card")[1] as HTMLElement);
    expect(useReaderStore.getState().focusedEvidenceId).toBe("ev_07");
  });

  test("an edge shows type, label, endpoints, provenance and evidence", () => {
    render(<Inspector graph={graph} selection={{ kind: "edge", ids: ["e_08"] }} />);
    const panel = screen.getByRole("article", { name: "Inspector: edge e_08" });
    expect(within(panel).getByRole("heading", { level: 2 })).toHaveTextContent("data flow");
    expect(panel).toHaveTextContent("Score fusion → Listwise cross-encoder reranker");
    expect(within(panel).getByRole("region", { name: "Label" })).toHaveTextContent(
      "top-100 passages",
    );
    expect(within(panel).getByText("explicit")).toBeInTheDocument();
    expect(within(panel).getAllByTestId("evidence-card").length).toBeGreaterThan(0);
  });

  test("a merged edge selection lists every underlying edge", () => {
    render(<Inspector graph={graph} selection={{ kind: "edge", ids: ["e_08", "e_12"] }} />);
    expect(screen.getAllByRole("article")).toHaveLength(2);
  });

  test("incoming/outgoing rows and children navigate to that node", () => {
    render(<Inspector graph={graph} selection={{ kind: "node", id: "stage_retrieval" }} />);
    fireEvent.click(screen.getByRole("button", { name: /Score fusion/ }));
    expect(useReaderStore.getState().selection).toEqual({ kind: "node", id: "algo_score_fusion" });
  });

  test("failed evidence is collapsed under Unverified quotes", () => {
    const g = structuredClone(graph);
    const ev = g.evidence.find((e) => e.id === "ev_09");
    if (ev) ev.verification = "failed";
    render(<Inspector graph={g} selection={{ kind: "node", id: "algo_score_fusion" }} />);
    expect(screen.getByText("Unverified quotes (1)")).toBeInTheDocument();
  });
});
