import { useState } from "react";
import { LibraryScreen } from "./features/library/LibraryScreen";
import type { LayoutFn } from "./features/reader/layout";
import { Workspace } from "./features/workspace/Workspace";

/** Library, or the workspace of one project. `?project=<id>` opens that project directly. */
export default function App({ layout }: { layout?: LayoutFn }) {
  const [openId, setOpenId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get("project"),
  );
  return openId ? (
    <Workspace key={openId} projectId={openId} layout={layout} onClose={() => setOpenId(null)} />
  ) : (
    <LibraryScreen onOpen={setOpenId} />
  );
}
