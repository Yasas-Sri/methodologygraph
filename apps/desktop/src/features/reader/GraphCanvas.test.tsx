import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeAll, describe, expect, test } from "vitest";
import hyre from "../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import type { Graph } from "../../lib/types/generated/graph";
import { installReactFlowMocks } from "../../test/reactFlowMocks";
import { syncLayout } from "../../test/syncLayout";
import { GraphCanvas } from "./GraphCanvas";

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
    for (const name of STAGE_NAMES) expect(await screen.findByText(name)).toBeInTheDocument();
  });
});
