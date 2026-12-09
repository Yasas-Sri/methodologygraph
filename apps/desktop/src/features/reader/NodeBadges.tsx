import { TriangleAlert, User } from "lucide-react";
import type { Node } from "../../lib/types/generated/graph";
import type { ViewNode } from "./graphView";

/** training / inference chip; `both` and `unknown` show nothing (matches the phase filter). */
export function PhaseChip({ phase }: { phase: Node["phase"] }) {
  if (phase !== "training" && phase !== "inference") return null;
  return (
    <span
      className={`rounded px-1 text-[10px] leading-4 font-medium ${phase === "training" ? "bg-orange-100 text-orange-800" : "bg-sky-100 text-sky-800"}`}
      title={phase === "training" ? "Used only in training" : "Used only at inference / test time"}
    >
      {phase}
    </span>
  );
}

/** Phase, novel ★, user-added, missing-details ⚠ count and "unsupported" chip (ui-spec §3.2). */
export function NodeBadges({ view, phase = true }: { view: ViewNode; phase?: boolean }) {
  const { node } = view;
  return (
    <span className="flex shrink-0 items-center gap-1 text-xs">
      {phase && <PhaseChip phase={node.phase} />}
      {node.contribution === "novel" && (
        <span
          className="text-base leading-none font-bold text-violet-700"
          title="Novel in this paper"
          aria-label="novel"
        >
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
