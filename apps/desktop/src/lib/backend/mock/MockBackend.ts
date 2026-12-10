// In-memory Backend serving the sample fixtures (HyRe first). Used by tests and `pnpm dev:mock`.
// Imported projects behave like the real app before parsing: the HyRe PDF, no document, no graph.

import hyreGraph from "../../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import kestrelGraph from "../../../../../../fixtures/expected-graphs/kestrel-sample.graph.json";
import hyreDocument from "../../../../../../fixtures/papers/hyre-sample/normalized-document.json";
import hyrePdf from "../../../../../../fixtures/papers/hyre-sample/paper.pdf?inline";
import kestrelDocument from "../../../../../../fixtures/papers/kestrel-sample/normalized-document.json";
import kestrelPdf from "../../../../../../fixtures/papers/kestrel-sample/paper.pdf?inline";
import type { Document } from "../../types/generated/document";
import type { Graph } from "../../types/generated/graph";
import type {
  ApplyResult,
  Backend,
  JobId,
  MergeReport,
  OpenProject,
  ProjectSummary,
  Settings,
} from "../Backend";
import { applyEditOps, type EditOp } from "../editOps";

export const HYRE_PROJECT_ID = "hyre_sample";
export const KESTREL_PROJECT_ID = "kestrel_sample";

interface Fixture {
  name: string;
  graph: Graph;
  document: Document;
  pdf: string;
}

// JSON imports widen string literals; the fixtures are schema-validated by the Python and Rust suites.
const FIXTURES = new Map<string, Fixture>([
  [
    HYRE_PROJECT_ID,
    {
      name: "HyRe sample",
      graph: hyreGraph as unknown as Graph,
      document: hyreDocument as unknown as Document,
      pdf: hyrePdf,
    },
  ],
  [
    KESTREL_PROJECT_ID,
    {
      name: "Kestrel sample",
      graph: kestrelGraph as unknown as Graph,
      document: kestrelDocument as unknown as Document,
      pdf: kestrelPdf,
    },
  ],
]);

const DEFAULT_SETTINGS: Settings = {
  provider: {
    kind: "openai_compatible",
    base_url: "http://127.0.0.1:8080/v1",
    model: "local-model",
    api_key_env: null,
    temperature: 0,
    max_tokens: 2048,
    structured_output: "json_schema",
  },
  parser: "docling",
  remote_warning_acknowledged: false,
};

function dataUrlToBytes(dataUrl: string): Uint8Array {
  const binary = atob(dataUrl.slice(dataUrl.indexOf(",") + 1));
  return Uint8Array.from(binary, (c) => c.charCodeAt(0));
}

function unsupported(what: string): never {
  throw new Error(`MockBackend does not support ${what}`);
}

/** Same shape as the Tauri backend's errors, so the UI handles both alike. */
function fail(code: string, message: string): never {
  throw Object.assign(new Error(message), { code });
}

interface MockProject {
  name: string;
  path: string;
  pdf: string;
  document: Document | null;
  graph: Graph | null;
  lastOpened: string | null;
}

export class MockBackend implements Backend {
  private projects = new Map<string, MockProject>(
    [...FIXTURES].map(([id, f]) => [
      id,
      {
        name: f.name,
        path: `/mock/${id}`,
        pdf: f.pdf,
        document: structuredClone(f.document),
        graph: structuredClone(f.graph),
        lastOpened: null,
      },
    ]),
  );
  private settings: Settings = structuredClone(DEFAULT_SETTINGS);
  private nextId = 1;

  private project(id: string): MockProject {
    const p = this.projects.get(id);
    if (!p) fail("not_found", `no project with id '${id}'`);
    return p;
  }

  private summary(id: string): ProjectSummary {
    const p = this.project(id);
    const meta = p.document?.metadata;
    return {
      id,
      name: p.name,
      path: p.path,
      paperTitle: meta?.title ?? null,
      authors: meta?.authors ?? [],
      status: p.graph ? "extracted" : p.document ? "ready" : "parsing",
      lastOpened: p.lastOpened,
    };
  }

  async listProjects(): Promise<ProjectSummary[]> {
    return [...this.projects.keys()].map((id) => this.summary(id));
  }

  /** The mock has no file dialog; it pretends the user picked this path. */
  async pickPdf(): Promise<string | null> {
    return "/mock/imports/paper.pdf";
  }

  async createProject(name: string, pdfPath: string): Promise<ProjectSummary> {
    const existing = [...this.projects].find(([, p]) => p.path === `/mock/imported/${pdfPath}`);
    if (existing) fail("duplicate", `this PDF is already in the library as '${existing[1].name}'`);
    const id = `p_mock${this.nextId++}`;
    this.projects.set(id, {
      name,
      path: `/mock/imported/${pdfPath}`,
      pdf: hyrePdf,
      document: null,
      graph: null,
      lastOpened: null,
    });
    return this.summary(id);
  }

  async openProject(id: string): Promise<OpenProject> {
    const p = this.project(id);
    p.lastOpened = new Date().toISOString();
    return {
      project: this.summary(id),
      document: structuredClone(p.document),
      graph: structuredClone(p.graph),
    };
  }

  async applyEdits(projectId: string, ops: EditOp[]): Promise<ApplyResult> {
    const p = this.project(projectId);
    if (!p.graph) fail("no_graph", `project '${projectId}' has no graph yet`);
    p.graph = applyEditOps(p.graph, ops);
    return { graph: structuredClone(p.graph), warnings: [] };
  }

  async closeProject(): Promise<void> {}

  async createEmptyGraph(projectId: string): Promise<Graph> {
    const p = this.project(projectId);
    if (p.graph) fail("has_graph", `project '${projectId}' already has a graph`);
    const suffix = projectId.replace(/^p_/, "");
    p.graph = {
      schema_version: "1.0",
      graph_id: `graph_${suffix}`,
      paper: {
        paper_id: `paper_${suffix}`,
        title: p.name,
        authors: [],
        source_sha256: "0".repeat(64),
        document_id: `doc_${suffix}`,
      },
      nodes: [],
      edges: [],
      evidence: [],
      reproducibility: [],
      revision: { number: 1, created_at: new Date().toISOString(), reason: "manual_creation" },
    };
    return structuredClone(p.graph);
  }

  async removeProject(projectId: string): Promise<void> {
    this.project(projectId);
    this.projects.delete(projectId);
  }

  async revealProject(projectId: string): Promise<void> {
    this.project(projectId);
  }

  async startParse(): Promise<JobId> {
    return unsupported("parsing");
  }

  async startExtraction(): Promise<JobId> {
    return unsupported("extraction");
  }

  async cancelJob(): Promise<void> {}

  // The mock never runs jobs, so there are no events to deliver.
  onJobEvent: Backend["onJobEvent"] = () => () => {};

  async promoteCandidate(): Promise<MergeReport> {
    return unsupported("promoting candidates");
  }

  async exportGraph(projectId: string, format: "json" | "mermaid" | "dot"): Promise<string> {
    this.project(projectId);
    return `/mock/${projectId}/exports/graph.${format === "mermaid" ? "mmd" : format}`;
  }

  async getSettings(): Promise<Settings> {
    return structuredClone(this.settings);
  }

  async saveSettings(s: Settings): Promise<void> {
    this.settings = structuredClone(s);
  }

  async readPdfBytes(projectId: string): Promise<Uint8Array> {
    return dataUrlToBytes(this.project(projectId).pdf);
  }
}
