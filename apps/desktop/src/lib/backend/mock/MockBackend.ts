// In-memory Backend serving the sample fixtures (HyRe first). Used by tests and `pnpm dev:mock`.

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

export class MockBackend implements Backend {
  private graphs = new Map([...FIXTURES].map(([id, f]) => [id, structuredClone(f.graph)]));
  private settings: Settings = structuredClone(DEFAULT_SETTINGS);

  private fixture(id: string): Fixture {
    const f = FIXTURES.get(id);
    if (!f) throw new Error(`unknown project '${id}'`);
    return f;
  }

  private checkId(id: string): void {
    this.fixture(id);
  }

  private summary(id: string): ProjectSummary {
    return {
      id,
      name: this.fixture(id).name,
      path: `/mock/${id}`,
      paperTitle: this.fixture(id).graph.paper.title,
      status: "extracted",
      lastOpened: null,
    };
  }

  async listProjects(): Promise<ProjectSummary[]> {
    return [...FIXTURES.keys()].map((id) => this.summary(id));
  }

  async createProject(): Promise<ProjectSummary> {
    return unsupported("creating projects");
  }

  async openProject(id: string): Promise<OpenProject> {
    return {
      project: this.summary(id),
      document: structuredClone(this.fixture(id).document),
      graph: structuredClone(this.graphs.get(id) ?? null),
    };
  }

  async applyEdits(projectId: string, ops: EditOp[]): Promise<ApplyResult> {
    const graph = applyEditOps(this.graphs.get(projectId) ?? this.fixture(projectId).graph, ops);
    this.graphs.set(projectId, graph);
    return { graph: structuredClone(graph), warnings: [] };
  }

  async closeProject(): Promise<void> {}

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
    return dataUrlToBytes(this.fixture(projectId).pdf);
  }
}
