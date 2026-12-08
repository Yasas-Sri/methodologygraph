import { useEffect, useState } from "react";
import { GraphCanvas } from "./features/reader/GraphCanvas";
import { Inspector } from "./features/reader/Inspector";
import type { LayoutFn } from "./features/reader/layout";
import { useReaderStore } from "./features/reader/readerStore";
import type { OpenProject } from "./lib/backend/Backend";
import { useBackend } from "./lib/backend/backendContext";

// Until the library screen (P1-04), the app opens the first project the backend lists.
export default function App({ layout }: { layout?: LayoutFn }) {
  const backend = useBackend();
  const [project, setProject] = useState<OpenProject | null>(null);
  const [error, setError] = useState<string | null>(null);
  const selection = useReaderStore((s) => s.selection);

  useEffect(() => {
    backend
      .listProjects()
      .then(async ([first]) => {
        if (first) setProject(await backend.openProject(first.id));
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
          <main className="min-w-0 flex-1">
            <GraphCanvas graph={project.graph} layout={layout} />
          </main>
          {/* PDF panel goes above the inspector in P0-09 (ui-spec §2). */}
          <aside className="w-96 shrink-0 overflow-y-auto border-l bg-white" aria-label="Inspector">
            <Inspector graph={project.graph} selection={selection} />
          </aside>
        </div>
      )}
    </div>
  );
}
