import { TriangleAlert, User } from "lucide-react";
import type { ViewNode } from "./graphView";

/** Novel ★, user-added, missing-details ⚠ count and "unsupported" chip (ui-spec §3.2). */
export function NodeBadges({ view }: { view: ViewNode }) {
  const { node } = view;
  return (
    <span className="flex shrink-0 items-center gap-1 text-xs">
      {node.contribution === "novel" && (
        <span className="text-violet-700" title="Novel in this paper" aria-label="novel">
          ★
        </span>
      )}
      {node.provenance === "user_added" && <User className="size-3.5" aria-label="user added" />}
      {node.missing.length > 0 && (
        <span
          className="flex items-center gap-0.5 rounded bg-amber-100 px-1 text-amber-800"
          title={node.missing.map((m) => m.field).join(", ")}
          aria-label={`${node.missing.length} missing details`}
        >
          <TriangleAlert className="size-3" />
          {node.missing.length}
        </span>
      )}
      {view.unsupported && (
        <span className="rounded bg-red-100 px-1 text-red-700" title="No verified evidence">
          unsupported
        </span>
      )}
    </span>
  );
}
