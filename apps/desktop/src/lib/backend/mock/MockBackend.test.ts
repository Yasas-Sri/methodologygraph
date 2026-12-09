import { describe, expect, test } from "vitest";
import { HYRE_PROJECT_ID, KESTREL_PROJECT_ID, MockBackend } from "./MockBackend";

async function bm25Name(backend: MockBackend): Promise<string | undefined> {
  const { graph } = await backend.openProject(HYRE_PROJECT_ID);
  return graph?.nodes.find((n) => n.id === "comp_bm25")?.name;
}

describe("MockBackend", () => {
  test("opens the HyRe project with its graph and document", async () => {
    const backend = new MockBackend();
    const summaries = await backend.listProjects();
    expect(summaries.map((s) => s.id)).toEqual([HYRE_PROJECT_ID, KESTREL_PROJECT_ID]);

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

  test("serves the Kestrel pilot paper, with edits kept per project", async () => {
    const backend = new MockBackend();
    const kestrel = await backend.openProject(KESTREL_PROJECT_ID);
    expect(kestrel.graph?.nodes).toHaveLength(27);
    expect(kestrel.document?.document_id).toBe(kestrel.graph?.paper.document_id);
    expect((await backend.readPdfBytes(KESTREL_PROJECT_ID)).byteLength).toBeGreaterThan(1000);

    await backend.applyEdits(KESTREL_PROJECT_ID, [{ op: "delete_node", id: "metric_macro_f1" }]);
    expect((await backend.openProject(KESTREL_PROJECT_ID)).graph?.nodes).toHaveLength(26);
    expect((await backend.openProject(HYRE_PROJECT_ID)).graph?.nodes).toHaveLength(28);
  });
});
