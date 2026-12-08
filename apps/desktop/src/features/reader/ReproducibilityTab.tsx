// Reproducibility tab (docs/ui-spec.md §6).
import { useState } from "react";
import type { Graph } from "../../lib/types/generated/graph";
import { checklistMarkdown, itemLabel, STATUS_MARK, summary } from "./checklist";
import { useReaderStore } from "./readerStore";

const STATUS_STYLE = {
  found: "text-emerald-700",
  partial: "text-amber-700",
  not_found: "text-red-700",
};

export function ReproducibilityTab({ graph }: { graph: Graph }) {
  const [gapsOnly, setGapsOnly] = useState(false);
  const [copied, setCopied] = useState(false);
  const { select, focusEvidence } = useReaderStore();
  const page = new Map(graph.evidence.map((e) => [e.id, e.page]));
  const name = new Map(graph.nodes.map((n) => [n.id, n.name]));
  const items = graph.reproducibility.filter((c) => !gapsOnly || c.status !== "found");

  const copy = () =>
    navigator.clipboard.writeText(checklistMarkdown(graph)).then(
      () => setCopied(true),
      (e: unknown) => console.error("copy failed", e),
    );

  return (
    <div className="h-full overflow-auto p-4">
      <div className="mb-3 flex items-center gap-4 text-sm">
        <strong data-testid="checklist-summary">{summary(graph.reproducibility)}</strong>
        <label className="flex items-center gap-1">
          <input
            type="checkbox"
            checked={gapsOnly}
            onChange={(e) => setGapsOnly(e.target.checked)}
          />
          Show only gaps
        </label>
        <button
          type="button"
          className="ml-auto rounded border bg-white px-2 py-1"
          onClick={() => void copy()}
        >
          {copied ? "Copied" : "Copy as Markdown"}
        </button>
      </div>
      <table className="w-full border-collapse bg-white text-sm">
        <thead className="text-left text-xs text-neutral-500 uppercase">
          <tr>
            <th className="border-b p-2">Item</th>
            <th className="border-b p-2">Status</th>
            <th className="border-b p-2">Value</th>
            <th className="border-b p-2">Evidence</th>
            <th className="border-b p-2">Nodes</th>
          </tr>
        </thead>
        <tbody>
          {items.map((c, i) => (
            <tr key={`${c.key}-${i}`} className="align-top">
              <td className="border-b p-2 font-medium">{itemLabel(c)}</td>
              <td className={`border-b p-2 whitespace-nowrap ${STATUS_STYLE[c.status]}`}>
                {STATUS_MARK[c.status]}
              </td>
              <td className="border-b p-2">{c.value ?? "—"}</td>
              <td className="border-b p-2 whitespace-nowrap">
                {c.evidence_ids.map((id) => (
                  <button
                    key={id}
                    type="button"
                    className="mr-1 mb-1 rounded bg-sky-50 px-1.5 text-sky-700 hover:bg-sky-100"
                    onClick={() => focusEvidence(id)}
                  >
                    p. {page.get(id) ?? "?"}
                  </button>
                ))}
              </td>
              <td className="border-b p-2">
                {(c.node_ids ?? []).map((id) => (
                  <button
                    key={id}
                    type="button"
                    className="mr-2 text-left text-sky-700 hover:underline"
                    onClick={() => select({ kind: "node", id })}
                  >
                    {name.get(id) ?? id}
                  </button>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
