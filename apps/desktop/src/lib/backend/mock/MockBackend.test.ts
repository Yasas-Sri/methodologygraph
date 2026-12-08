import { describe, expect, test } from "vitest";
import { HYRE_PROJECT_ID, MockBackend } from "./MockBackend";

async function bm25Name(backend: MockBackend): Promise<string | undefined> {
  const { graph } = await backend.openProject(HYRE_PROJECT_ID);
  return graph?.nodes.find((n) => n.id === "comp_bm25")?.name;
}

describe("MockBackend", () => {
  test("opens the HyRe project with its graph and document", async () => {
    const backend = new MockBackend();
    const [summary] = await backend.listProjects();
    expect(summary?.id).toBe(HYRE_PROJECT_ID);

    const project = await backend.openProject(HYRE_PROJECT_ID);
    expect(project.graph?.nodes).toHaveLength(28);
    expect(project.document?.document_id).toBe(project.graph?.paper.document_id);
  });

  test("applies an update_node op and marks the node edited", async () => {
    const backend = new MockBackend();
    const original = await bm25Name(backend);
    const result = await backend.applyEdits(HYRE_PROJECT_ID, [
      { op: "update_node", id: "comp_bm25", patch: { name: "BM25 (sparse)" } },
    ]);
    const node = result.graph.nodes.find((n) => n.id === "comp_bm25");
    expect(node?.name).toBe("BM25 (sparse)");
    expect(node?.review_status).toBe("edited");

    expect(await bm25Name(backend)).toBe("BM25 (sparse)");
    // Each instance starts from the pristine fixture.
    expect(await bm25Name(new MockBackend())).toBe(original);
  });

  test("a failing batch leaves the graph unchanged", async () => {
    const backend = new MockBackend();
    const original = await bm25Name(backend);
    await expect(
      backend.applyEdits(HYRE_PROJECT_ID, [
        { op: "update_node", id: "comp_bm25", patch: { name: "changed" } },
        { op: "delete_node", id: "no_such_node" },
      ]),
    ).rejects.toThrow("no_such_node");
    expect(await bm25Name(backend)).toBe(original);
  });

  test("serves the PDF bytes", async () => {
    const bytes = await new MockBackend().readPdfBytes(HYRE_PROJECT_ID);
    expect(new TextDecoder().decode(bytes.slice(0, 5))).toBe("%PDF-");
  });
});
