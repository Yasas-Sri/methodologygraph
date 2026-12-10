// Library (ui-spec §1): project cards with title, authors, status and last opened, plus
// New project, Open, Reveal folder and Remove (deleting files needs a second confirmation).

import { useCallback, useEffect, useState } from "react";
import type { ProjectStatus, ProjectSummary } from "../../lib/backend/Backend";
import { useBackend } from "../../lib/backend/backendContext";
import { backendError } from "../../lib/backend/errors";
import { RemoteBadge } from "../settings/RemoteBadge";

const STATUS_STYLE: Record<ProjectStatus, string> = {
  parsing: "bg-amber-100 text-amber-900",
  ready: "bg-sky-100 text-sky-900",
  extracting: "bg-violet-100 text-violet-900",
  extracted: "bg-emerald-100 text-emerald-900",
};

/** "paper.pdf" or "/a/b/My Paper.PDF" → "My Paper". */
export function nameFromPath(path: string): string {
  const file = path.split(/[\\/]/).pop() ?? path;
  return file.replace(/\.pdf$/i, "") || "Untitled";
}

export function LibraryScreen({
  onOpen,
  onSettings,
}: {
  onOpen: (id: string) => void;
  onSettings: () => void;
}) {
  const backend = useBackend();
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(
    () =>
      backend
        .listProjects()
        .then(setProjects)
        .catch((e: unknown) => setError(backendError(e).message)),
    [backend],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function newProject() {
    setError(null);
    setBusy(true);
    try {
      const path = await backend.pickPdf();
      if (!path) return;
      const created = await backend.createProject(nameFromPath(path), path);
      onOpen(created.id);
    } catch (e) {
      setError(backendError(e).message);
    } finally {
      setBusy(false);
    }
  }

  async function run(action: () => Promise<void>) {
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(backendError(e).message);
    }
    await refresh();
  }

  return (
    <div className="h-screen overflow-y-auto bg-neutral-50 text-neutral-900">
      <header className="flex items-center gap-3 border-b bg-white px-4 py-2">
        <h1 className="text-base font-semibold">MethodGraph</h1>
        <span className="text-sm text-neutral-500">Library</span>
        <RemoteBadge />
        <button
          type="button"
          className="ml-auto text-sm text-neutral-600 hover:underline"
          onClick={onSettings}
        >
          Settings
        </button>
        <button
          type="button"
          className="rounded bg-neutral-900 px-3 py-1.5 text-sm text-white disabled:opacity-50"
          disabled={busy}
          onClick={() => void newProject()}
        >
          New project
        </button>
      </header>
      {error && (
        <p
          role="alert"
          className="mx-4 mt-4 rounded border border-red-200 bg-red-50 p-2 text-sm text-red-800"
        >
          {error}
        </p>
      )}
      {projects?.length === 0 && (
        <p className="p-8 text-center text-neutral-600">
          No projects yet. Choose <strong>New project</strong> to import a paper PDF.
        </p>
      )}
      <ul className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3" aria-label="Projects">
        {projects?.map((p) => (
          <ProjectCard
            key={p.id}
            project={p}
            onOpen={() => onOpen(p.id)}
            onReveal={() => void run(() => backend.revealProject(p.id))}
            onRemove={(deleteFiles) => void run(() => backend.removeProject(p.id, deleteFiles))}
          />
        ))}
      </ul>
    </div>
  );
}

function ProjectCard({
  project: p,
  onOpen,
  onReveal,
  onRemove,
}: {
  project: ProjectSummary;
  onOpen: () => void;
  onReveal: () => void;
  onRemove: (deleteFiles: boolean) => void;
}) {
  const [confirm, setConfirm] = useState<null | "remove" | "delete">(null);
  const title = p.paperTitle ?? p.name;
  return (
    <li aria-label={title} className="flex flex-col gap-2 rounded border bg-white p-3 shadow-sm">
      <button type="button" className="text-left font-medium hover:underline" onClick={onOpen}>
        {title}
      </button>
      {p.authors.length > 0 && <p className="text-sm text-neutral-600">{p.authors.join(", ")}</p>}
      <div className="flex items-center gap-2 text-xs text-neutral-500">
        <span className={`rounded px-1.5 py-0.5 font-medium ${STATUS_STYLE[p.status]}`}>
          {p.status}
        </span>
        <span>
          {p.lastOpened ? `opened ${new Date(p.lastOpened).toLocaleString()}` : "never opened"}
        </span>
      </div>
      {confirm === null && (
        <div className="flex gap-2 text-sm">
          <button type="button" className="rounded border px-2 py-0.5" onClick={onOpen}>
            Open
          </button>
          <button type="button" className="rounded border px-2 py-0.5" onClick={onReveal}>
            Reveal folder
          </button>
          <button
            type="button"
            className="ml-auto rounded px-2 py-0.5 text-red-700"
            onClick={() => setConfirm("remove")}
          >
            Remove…
          </button>
        </div>
      )}
      {confirm === "remove" && (
        <div
          className="flex flex-wrap items-center gap-2 text-sm"
          role="group"
          aria-label="Remove project"
        >
          <span>Remove from the library? Files stay on disk.</span>
          <button
            type="button"
            className="rounded border px-2 py-0.5"
            onClick={() => onRemove(false)}
          >
            Remove from library
          </button>
          <button
            type="button"
            className="rounded px-2 py-0.5 text-red-700"
            onClick={() => setConfirm("delete")}
          >
            Delete files…
          </button>
          <button type="button" className="rounded px-2 py-0.5" onClick={() => setConfirm(null)}>
            Cancel
          </button>
        </div>
      )}
      {confirm === "delete" && (
        <div
          className="flex flex-wrap items-center gap-2 text-sm"
          role="group"
          aria-label="Delete project files"
        >
          <span className="text-red-800">
            Permanently delete <code className="break-all">{p.path}</code>, including your edits?
          </span>
          <button
            type="button"
            className="rounded bg-red-700 px-2 py-0.5 text-white"
            onClick={() => onRemove(true)}
          >
            Delete permanently
          </button>
          <button type="button" className="rounded px-2 py-0.5" onClick={() => setConfirm(null)}>
            Cancel
          </button>
        </div>
      )}
    </li>
  );
}
