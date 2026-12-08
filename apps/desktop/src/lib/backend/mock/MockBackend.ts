// In-memory Backend serving the HyRe fixture. Used by tests and `pnpm dev:mock`.

import hyreGraph from "../../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import hyreDocument from "../../../../../../fixtures/papers/hyre-sample/normalized-document.json";
import hyrePdf from "../../../../../../fixtures/papers/hyre-sample/paper.pdf?inline";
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

// JSON imports widen string literals; the fixtures are schema-validated by the Python and Rust suites.
const fixtureGraph = hyreGraph as unknown as Graph;
const fixtureDocument = hyreDocument as unknown as Document;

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

export class MockBackend implements Backend {
  private graph: Graph = structuredClone(fixtureGraph);
  private settings: Settings = structuredClone(DEFAULT_SETTINGS);

  private summary(): ProjectSummary {
    return {
      id: HYRE_PROJECT_ID,
      name: "HyRe sample",
      path: `/mock/${HYRE_PROJECT_ID}`,
      paperTitle: fixtureGraph.paper.title,
      status: "extracted",
      lastOpened: null,
    };
  }

  private checkId(id: string): void {
    if (id !== HYRE_PROJECT_ID) throw new Error(`unknown project '${id}'`);
  }

  async listProjects(): Promise<ProjectSummary[]> {
    return [this.summary()];
  }

  async createProject(): Promise<ProjectSummary> {
    return unsupported("creating projects");
  }

  async openProject(id: string): Promise<OpenProject> {
    this.checkId(id);
    return {
      project: this.summary(),
      document: structuredClone(fixtureDocument),
      graph: structuredClone(this.graph),
    };
  }

  async applyEdits(projectId: string, ops: EditOp[]): Promise<ApplyResult> {
    this.checkId(projectId);
    this.graph = applyEditOps(this.graph, ops);
    return { graph: structuredClone(this.graph), warnings: [] };
  }

  async startParse(): Promise<JobId> {
    return unsupported("parsing");
  }

  async startExtraction(): Promise<JobId> {
    return unsupported("extraction");
  }

  async cancelJob(): Promise<void> {}

  // The mock never runs jobs, so there are no events to deliver.
  onJobEvent() {
    return () => {};
  }

  async promoteCandidate(): Promise<MergeReport> {
    return unsupported("promoting candidates");
  }

  async exportGraph(projectId: string, format: "json" | "mermaid" | "dot"): Promise<string> {
    this.checkId(projectId);
    return `/mock/${projectId}/exports/graph.${format === "mermaid" ? "mmd" : format}`;
  }

  async getSettings(): Promise<Settings> {
    return structuredClone(this.settings);
  }

  async saveSettings(s: Settings): Promise<void> {
    this.settings = structuredClone(s);
  }

  async readPdfBytes(projectId: string): Promise<Uint8Array> {
    this.checkId(projectId);
    return dataUrlToBytes(hyrePdf);
  }
}
