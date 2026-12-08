import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, test } from "vitest";
import hyre from "../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import type { Graph } from "../../lib/types/generated/graph";
import { installReactFlowMocks } from "../../test/reactFlowMocks";
import { syncLayout } from "../../test/syncLayout";
import { GraphCanvas } from "./GraphCanvas";
import { useReaderStore } from "./readerStore";

const graph = hyre as unknown as Graph;
const STAGE_NAMES = [
  "Hybrid first-stage retrieval",
  "Listwise reranking",
  "Answer generation",
  "Training",
  "Evaluation",
];

const nodeEl = (id: string) => document.querySelector(`[data-id="${id}"].react-flow__node`);
const edgeEl = (id: string) => document.querySelector(`[data-id="${id}"].react-flow__edge`);

beforeAll(installReactFlowMocks);

describe("GraphCanvas", () => {
  test("opens on collapsed stages with re-routed, merged edges", async () => {
    render(<GraphCanvas graph={graph} layout={syncLayout} />);
    await waitFor(() => expect(nodeEl("stage_retrieval")).not.toBeNull());

    // 5 collapsed stages, each with an Expand button, plus the 3 top-level nodes.
    expect(screen.getAllByRole("button", { name: /^Expand (?!all$)/ })).toHaveLength(5);
    for (const id of ["dataset_wikipedia", "prep_passage_split", "dataset_nq_test"]) {
      expect(nodeEl(id)).not.toBeNull();
    }
    expect(nodeEl("comp_bm25")).toBeNull();
    expect(
      within(nodeEl("stage_retrieval") as HTMLElement).getByText("5 items"),
    ).toBeInTheDocument();

    // algo_score_fusion -> model_reranker (e_08) is drawn stage -> stage, merged with e_12.
    await waitFor(() => expect(edgeEl("merged__stage_retrieval__stage_rerank")).not.toBeNull());
    expect(edgeEl("e_08")).toBeNull();
    expect(
      screen.getByTestId("edge-label-merged__stage_retrieval__stage_rerank"),
    ).toHaveTextContent("×2");
    expect(screen.getByTestId("edge-label-merged__stage_retrieval__stage_eval")).toHaveTextContent(
      "×3",
    );
  });

  test("expanding retrieval shows its 5 children with their edges", async () => {
    render(<GraphCanvas graph={graph} layout={syncLayout} />);
    const expand = await screen.findByRole("button", {
      name: "Expand Hybrid first-stage retrieval",
    });
    fireEvent.click(expand);

    await waitFor(() => expect(nodeEl("comp_bm25")).not.toBeNull());
    for (const id of [
      "comp_dense_encoder",
      "comp_faiss_index",
      "comp_score_norm",
      "algo_score_fusion",
    ]) {
      expect(nodeEl(id)).not.toBeNull();
    }
    await waitFor(() => expect(edgeEl("e_05")).not.toBeNull());
    // e_08 now leaves the child and enters the still-collapsed rerank stage on its own.
    expect(edgeEl("e_08")).not.toBeNull();
    expect(edgeEl("merged__stage_retrieval__stage_rerank")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Collapse Hybrid first-stage retrieval" }),
    ).toBeInTheDocument();
  });

  test("stage names render", async () => {
    render(<GraphCanvas graph={graph} layout={syncLayout} />);
    await waitFor(() => expect(nodeEl("stage_training")).not.toBeNull());
    STAGE_NAMES.forEach((name, i) => {
      const id = [
        "stage_retrieval",
        "stage_rerank",
        "stage_reading",
        "stage_training",
        "stage_eval",
      ][i];
      expect(nodeEl(id as string)).toHaveTextContent(name);
    });
  });
});

describe("toolbar and shortcuts (P0-10)", () => {
  beforeEach(() => useReaderStore.setState({ selection: null }));

  test('"Training" hides inference-only nodes', async () => {
    render(<GraphCanvas graph={graph} layout={syncLayout} />);
    await waitFor(() => expect(nodeEl("dataset_nq_test")).not.toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Training" }));
    await waitFor(() => expect(nodeEl("dataset_nq_test")).toBeNull());
    expect(nodeEl("stage_eval")).toBeNull();
    expect(nodeEl("stage_training")).not.toBeNull();
    expect(nodeEl("dataset_wikipedia")).not.toBeNull(); // phase "both"
  });

  test('searching "tau" finds objective_listwise and expands the Training stage', async () => {
    render(<GraphCanvas graph={graph} layout={syncLayout} />);
    await waitFor(() => expect(nodeEl("stage_training")).not.toBeNull());
    expect(nodeEl("objective_listwise")).toBeNull();
    const box = screen.getByRole("searchbox", { name: "Search nodes" });
    fireEvent.change(box, { target: { value: "tau" } });
    fireEvent.submit(box);
    await waitFor(() => expect(nodeEl("objective_listwise")).not.toBeNull());
    expect(screen.getByRole("button", { name: "Collapse Training" })).toBeInTheDocument();
    expect(useReaderStore.getState().selection).toEqual({ kind: "node", id: "objective_listwise" });
    expect(screen.getByText("1/1")).toBeInTheDocument();
  });

  test("keyboard: 2/1 switch phase, E/C expand and collapse the selected stage, arrows follow edges, Esc clears", async () => {
    render(<GraphCanvas graph={graph} layout={syncLayout} />);
    await waitFor(() => expect(nodeEl("dataset_nq_test")).not.toBeNull());
    fireEvent.keyDown(window, { key: "2" });
    await waitFor(() => expect(nodeEl("dataset_nq_test")).toBeNull());
    fireEvent.keyDown(window, { key: "1" });
    await waitFor(() => expect(nodeEl("dataset_nq_test")).not.toBeNull());

    act(() => useReaderStore.getState().select({ kind: "node", id: "stage_training" }));
    fireEvent.keyDown(window, { key: "e" });
    await waitFor(() => expect(nodeEl("objective_listwise")).not.toBeNull());
    fireEvent.keyDown(window, { key: "c" });
    await waitFor(() => expect(nodeEl("objective_listwise")).toBeNull());

    act(() => useReaderStore.getState().select({ kind: "node", id: "dataset_wikipedia" }));
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(useReaderStore.getState().selection).toEqual({ kind: "node", id: "prep_passage_split" });
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    expect(useReaderStore.getState().selection).toEqual({ kind: "node", id: "dataset_wikipedia" });

    fireEvent.keyDown(window, { key: "Escape" });
    expect(useReaderStore.getState().selection).toBeNull();
  });

  test("D dims reused nodes", async () => {
    render(<GraphCanvas graph={graph} layout={syncLayout} />);
    await waitFor(() => expect(nodeEl("dataset_wikipedia")).not.toBeNull());
    const reused = graph.nodes.find((n) => n.contribution === "reused" && !n.parent_id);
    if (!reused) throw new Error("fixture needs a top-level reused node");
    fireEvent.keyDown(window, { key: "d" });
    await waitFor(() => expect(nodeEl(reused.id)).toHaveClass("opacity-35"));
  });
});
