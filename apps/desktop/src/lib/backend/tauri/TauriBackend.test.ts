import { clearMocks, mockIPC } from "@tauri-apps/api/mocks";
import { afterEach, expect, test } from "vitest";
import { BackendError, TauriBackend } from "./TauriBackend";

afterEach(() => clearMocks());

test("calls the Rust command names with camelCase args", async () => {
  const calls: [string, unknown][] = [];
  mockIPC((cmd, args) => {
    calls.push([cmd, args]);
    return cmd === "list_projects" ? [] : null;
  });
  const b = new TauriBackend();
  await b.listProjects();
  await b.createProject("HyRe", "/papers/hyre.pdf");
  await b.openProject("p_1");
  await b.applyEdits("p_1", [{ op: "delete_edge", id: "e_01" }]);
  await b.closeProject("p_1");
  expect(calls).toEqual([
    ["list_projects", {}],
    ["create_project", { name: "HyRe", pdfPath: "/papers/hyre.pdf" }],
    ["open_project", { id: "p_1" }],
    ["apply_edits", { projectId: "p_1", ops: [{ op: "delete_edge", id: "e_01" }] }],
    ["close_project", { projectId: "p_1" }],
  ]);
});

test("PDF bytes arrive as a Uint8Array", async () => {
  mockIPC(() => new Uint8Array([37, 80, 68, 70]).buffer);
  const bytes = await new TauriBackend().readPdfBytes("p_1");
  expect(bytes).toBeInstanceOf(Uint8Array);
  expect([...bytes]).toEqual([37, 80, 68, 70]);
});

test("command errors become BackendError with the Rust code", async () => {
  mockIPC(() => {
    throw { code: "duplicate", message: "this PDF is already in the library as 'HyRe'" };
  });
  const err = await new TauriBackend().createProject("x", "/x.pdf").catch((e: unknown) => e);
  expect(err).toBeInstanceOf(BackendError);
  expect(err).toMatchObject({ code: "duplicate", message: expect.stringContaining("HyRe") });
});

test("cancelJob calls cancel_job", async () => {
  const calls: [string, unknown][] = [];
  mockIPC((cmd, args) => {
    calls.push([cmd, args]);
    return true;
  });
  await new TauriBackend().cancelJob("job_3");
  expect(calls).toEqual([["cancel_job", { jobId: "job_3" }]]);
});

test("methods from later tasks fail clearly", async () => {
  await expect(new TauriBackend().startParse()).rejects.toMatchObject({ code: "not_implemented" });
});
