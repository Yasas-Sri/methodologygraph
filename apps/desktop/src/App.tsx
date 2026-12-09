import { useEffect, useState } from "react";
import { PdfViewer } from "./features/pdf/PdfViewer";
import { GraphCanvas } from "./features/reader/GraphCanvas";
import { Inspector } from "./features/reader/Inspector";
import { NotationTab } from "./features/reader/NotationTab";
import { OutlineTab } from "./features/reader/OutlineTab";
import { ReproducibilityTab } from "./features/reader/ReproducibilityTab";
import type { LayoutFn } from "./features/reader/layout";
import { useReaderStore } from "./features/reader/readerStore";
import type { OpenProject } from "./lib/backend/Backend";
import { useBackend } from "./lib/backend/backendContext";

const TABS = ["Graph", "Reproducibility", "Notation", "Outline"] as const;
type Tab = (typeof TABS)[number];

// Until the library screen (P1-04), the app opens `?project=<id>` or else the first project listed.
export default function App({ layout }: { layout?: LayoutFn }) {
  const backend = useBackend();
  const [project, setProject] = useState<OpenProject | null>(null);
  const [pdf, setPdf] = useState<Uint8Array | null>(null);
  const [tab, setTab] = useState<Tab>("Graph");
  const [error, setError] = useState<string | null>(null);
  const selection = useReaderStore((s) => s.selection);

  useEffect(() => {
    backend
      .listProjects()
      .then(async (projects) => {
        // `?project=<id>` picks a project (reader pilot: open either sample paper).
        const wanted = new URLSearchParams(window.location.search).get("project");
        const chosen = projects.find((p) => p.id === wanted) ?? projects[0];
        if (!chosen) return;
        setProject(await backend.openProject(chosen.id));
        setPdf(await backend.readPdfBytes(chosen.id));
      })
      .catch((e: unknown) => setError(String(e)));
  }, [backend]);

  return (
    <div className="flex h-screen flex-col bg-neutral-50 text-neutral-900">
      <header className="flex items-center gap-3 border-b bg-white px-4 py-2">
        <h1 className="text-base font-semibold">MethodGraph</h1>
        {project && (
          <span className="truncate text-sm text-neutral-600">{project.project.paperTitle}</span>
        )}
      </header>
      {error && <p className="p-4 text-red-700">{error}</p>}
      {project?.graph && (
        <div className="flex min-h-0 flex-1">
          <main className="flex min-w-0 flex-1 flex-col">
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
              <div className={tab === "Graph" ? "h-full" : "hidden"}>
                <GraphCanvas graph={project.graph} layout={layout} active={tab === "Graph"} />
              </div>
              {tab === "Reproducibility" && <ReproducibilityTab graph={project.graph} />}
              {tab === "Notation" && <NotationTab graph={project.graph} />}
              {tab === "Outline" && <OutlineTab document={project.document} />}
            </div>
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
              <Inspector graph={project.graph} selection={selection} />
            </aside>
          </div>
        </div>
      )}
    </div>
  );
}
