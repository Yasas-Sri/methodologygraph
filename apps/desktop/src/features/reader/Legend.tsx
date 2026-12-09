// Always-available key to the canvas encoding (ui-spec §3.2), added after the P0 pilot:
// the ★ and ⚠ markers went unnoticed without one.
import { TriangleAlert, User } from "lucide-react";
import type { ReactNode } from "react";
import { EDGE_TAG } from "./encoding";
import { PhaseChip } from "./NodeBadges";

const swatch = "inline-block h-4 w-7 shrink-0 rounded-sm bg-white";

function Row({ mark, children }: { mark: ReactNode; children: ReactNode }) {
  return (
    <li className="flex items-center gap-2">
      <span className="flex w-20 shrink-0 justify-center">{mark}</span>
      <span>{children}</span>
    </li>
  );
}

function Line({ dashed = false, thin = false }: { dashed?: boolean; thin?: boolean }) {
  return (
    <svg width="44" height="8" aria-hidden>
      <line
        x1="0"
        y1="4"
        x2="44"
        y2="4"
        stroke={thin ? "#8a8a8a" : "#404040"}
        strokeWidth={thin ? 1 : 1.75}
        strokeDasharray={dashed ? "6 4" : undefined}
      />
    </svg>
  );
}

/** Relations drawn as thin tagged edges (everything except data flow). */
const RELATIONS = Object.entries(EDGE_TAG).filter(([type]) => type !== "data_flow");

export function Legend() {
  return (
    <details
      open
      className="w-60 rounded border bg-white/95 text-[11px] leading-tight shadow-sm"
      aria-label="Legend"
    >
      <summary className="cursor-pointer px-2 py-1 font-semibold">Legend</summary>
      <div className="space-y-1.5 px-2 pb-2">
        <ul className="space-y-0.5">
          <Row mark={<span className="text-base leading-none font-bold text-violet-700">★</span>}>
            New in this paper
          </Row>
          <Row mark={<span className={`${swatch} border border-neutral-400 !bg-neutral-100`} />}>
            Reused from prior work
          </Row>
          <Row
            mark={
              <span className="flex items-center gap-0.5 rounded bg-amber-100 px-1 text-amber-800">
                <TriangleAlert className="size-3" />2
              </span>
            }
          >
            Details the paper doesn&apos;t give
          </Row>
          <Row mark={<span className="rounded bg-red-100 px-1 text-red-700">unsupported</span>}>
            No verified quote behind it
          </Row>
          <Row mark={<span className={`${swatch} border border-dashed border-neutral-500`} />}>
            Inferred, not stated outright
          </Row>
          <Row mark={<span className={`${swatch} border border-dotted border-neutral-500`} />}>
            Baseline
          </Row>
          <Row mark={<User className="size-3.5" />}>Added by you</Row>
          <Row mark={<PhaseChip phase="training" />}>Only in training</Row>
          <Row mark={<PhaseChip phase="inference" />}>Only at test time</Row>
        </ul>
        <ul className="space-y-0.5 border-t pt-1.5">
          <Row mark={<Line />}>Data flow (label on hover)</Row>
          <Row mark={<Line thin />}>
            <span title={RELATIONS.map(([, tag]) => tag).join(", ")}>
              Other relation, tagged (e.g. {RELATIONS.map(([, tag]) => tag).join(", ")})
            </span>
          </Row>
          <Row mark={<Line dashed />}>Inferred edge</Row>
          <Row mark={<span className="rounded bg-neutral-200 px-1 font-medium">×2</span>}>
            Several edges merged
          </Row>
        </ul>
      </div>
    </details>
  );
}
