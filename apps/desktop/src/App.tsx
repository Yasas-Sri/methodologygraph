import { useEffect, useState } from "react";
import { trackJobs } from "./features/jobs/useJob";
import { LibraryScreen } from "./features/library/LibraryScreen";
import type { LayoutFn } from "./features/reader/layout";
import { SettingsScreen } from "./features/settings/SettingsScreen";
import { useSettingsStore } from "./features/settings/settingsStore";
import { Workspace } from "./features/workspace/Workspace";
import { useBackend } from "./lib/backend/backendContext";

type View = { kind: "library" } | { kind: "settings" } | { kind: "project"; id: string };

/** Library, settings, or one project's workspace. `?project=<id>` opens that project directly. */
export default function App({ layout }: { layout?: LayoutFn }) {
  const backend = useBackend();
  const [view, setView] = useState<View>(() => {
    const id = new URLSearchParams(window.location.search).get("project");
    return id ? { kind: "project", id } : { kind: "library" };
  });

  useEffect(() => trackJobs(backend), [backend]);

  useEffect(() => {
    // Without settings the remote badge just stays hidden; the Settings screen shows the error.
    useSettingsStore
      .getState()
      .load(backend)
      .catch(() => {});
  }, [backend]);

  const library = () => setView({ kind: "library" });
  if (view.kind === "project") {
    return <Workspace key={view.id} projectId={view.id} layout={layout} onClose={library} />;
  }
  if (view.kind === "settings") return <SettingsScreen onBack={library} />;
  return (
    <LibraryScreen
      onOpen={(id) => setView({ kind: "project", id })}
      onSettings={() => setView({ kind: "settings" })}
    />
  );
}
