import { useEffect, useState } from "react";
import { PdfViewer } from "../pdf/PdfViewer";
import { GraphCanvas } from "../reader/GraphCanvas";
import { Inspector } from "../reader/Inspector";
import { NotationTab } from "../reader/NotationTab";
import { OutlineTab } from "../reader/OutlineTab";
import { ReproducibilityTab } from "../reader/ReproducibilityTab";
import type { LayoutFn } from "../reader/layout";
import { useReaderStore } from "../reader/readerStore";
import type { OpenProject } from "../../lib/backend/Backend";
import { useBackend } from "../../lib/backend/backendContext";
import { backendError } from "../../lib/backend/errors";
import { RemoteBadge } from "../settings/RemoteBadge";

const TABS = ["Graph", "Reproducibility", "Notation", "Outline"] as const;
type Tab = (typeof TABS)[number];

/** Project workspace (ui-spec §2): graph area with tabs on the left, PDF and inspector on the right. */
export function Workspace({
  projectId,
  layout,
  onClose,
}: {
  projectId: string;
  layout?: LayoutFn;
  onClose: () => void;
}) {
  const backend = useBackend();
  const [project, setProject] = useState<OpenProject | null>(null);
  const [pdf, setPdf] = useState<Uint8Array | null>(null);
  const [tab, setTab] = useState<Tab>("Graph");
  const [error, setError] = useState<string | null>(null);
  const selection = useReaderStore((s) => s.selection);

  useEffect(() => {
    useReaderStore.getState().select(null); // a selection from another project means nothing here
    let live = true;
    Promise.all([backend.openProject(projectId), backend.readPdfBytes(projectId)])
      .then(([p, bytes]) => {
        if (!live) return;
        setProject(p);
        setPdf(bytes);
      })
      .catch((e: unknown) => live && setError(backendError(e).message));
    return () => {
      live = false;
    };
  }, [backend, projectId]);

  async function close() {
    try {
      await backend.closeProject(projectId);
    } finally {
      onClose();
    }
  }

  async function buildManually() {
    try {
      const graph = await backend.createEmptyGraph(projectId);
      setProject((p) => p && { ...p, graph });
    } catch (e) {
      setError(backendError(e).message);
    }
  }

  return (
    <div className="flex h-screen flex-col bg-neutral-50 text-neutral-900">
      <header className="flex items-center gap-3 border-b bg-white px-4 py-2">
        <button
          type="button"
          className="text-sm text-neutral-600 hover:underline"
          onClick={() => void close()}
        >
          ← Library
        </button>
        <h1 className="text-base font-semibold">MethodGraph</h1>
        {project && (
          <span className="truncate text-sm text-neutral-600">
            {project.project.paperTitle ?? project.project.name}
          </span>
        )}
        <RemoteBadge />
      </header>
      {error && <p className="p-4 text-red-700">{error}</p>}
      {project && (
        <div className="flex min-h-0 flex-1">
          <main className="flex min-w-0 flex-1 flex-col">
            {project.graph === null ? (
              <EmptyGraph onBuild={() => void buildManually()} />
            ) : (
              <>
                <div role="tablist" className="flex gap-1 border-b bg-white px-2 text-sm">
                  {TABS.map((t) => (
                    <button
                      key={t}
                      type="button"
                      role="tab"
                      aria-selected={tab === t}
                      className={`border-b-2 px-3 py-1.5 ${tab === t ? "border-neutral-900 font-medium" : "border-transparent text-neutral-600"}`}
                      onClick={() => setTab(t)}
                    >
                      {t}
                    </button>
                  ))}
                </div>
                <div role="tabpanel" aria-label={tab} className="min-h-0 flex-1">
                  {/* The canvas stays mounted so expand state and viewport survive tab switches. */}
                  <div className={tab === "Graph" ? "relative h-full" : "hidden"}>
                    <GraphCanvas graph={project.graph} layout={layout} active={tab === "Graph"} />
                    {project.graph.nodes.length === 0 && (
                      <p className="pointer-events-none absolute top-1/2 right-64 left-0 px-4 text-center text-sm text-neutral-500">
                        The graph is empty. Adding nodes and edges comes with Review mode.
                      </p>
                    )}
                  </div>
                  {tab === "Reproducibility" && <ReproducibilityTab graph={project.graph} />}
                  {tab === "Notation" && <NotationTab graph={project.graph} />}
                  {tab === "Outline" && <OutlineTab document={project.document} />}
                </div>
              </>
            )}
          </main>
          {/* ui-spec §2: PDF on top, inspector below. */}
          <div className="flex w-[min(42rem,45%)] shrink-0 flex-col border-l">
            <section className="min-h-0 flex-[3]" aria-label="PDF">
              {pdf && <PdfViewer bytes={pdf} graph={project.graph} />}
            </section>
            <aside
              className="min-h-0 flex-[2] overflow-y-auto border-t bg-white"
              aria-label="Inspector"
            >
              {project.graph && <Inspector graph={project.graph} selection={selection} />}
            </aside>
          </div>
        </div>
      )}
    </div>
  );
}

function EmptyGraph({ onBuild }: { onBuild: () => void }) {
  return (
    <section
      aria-label="No graph yet"
      className="m-auto flex max-w-md flex-col items-center gap-3 p-8 text-center"
    >
      <h2 className="text-lg font-semibold">No graph yet</h2>
      <p className="text-sm text-neutral-600">
        Extract the methodology from the paper with a language model, or start an empty graph and
        build it yourself.
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          disabled
          title="Extraction arrives in a later version"
          className="rounded bg-neutral-900 px-3 py-1.5 text-sm text-white disabled:opacity-40"
        >
          Run extraction
        </button>
        <button type="button" className="rounded border px-3 py-1.5 text-sm" onClick={onBuild}>
          Build manually
        </button>
      </div>
    </section>
  );
}
