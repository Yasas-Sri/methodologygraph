import { useEffect, useState } from "react";
import type { JobEvent, JobId } from "../../lib/backend/Backend";
import { useBackend } from "../../lib/backend/backendContext";

export interface JobState {
  status: "running" | "succeeded" | "failed" | "cancelled";
  progress: Extract<JobEvent, { kind: "progress" }> | null;
  result: Record<string, unknown> | null;
  error: Extract<JobEvent, { kind: "error" }> | null;
}

const START: JobState = { status: "running", progress: null, result: null, error: null };

/** Follow one job's events (architecture.md §5): latest progress, then its result or error. */
export function useJob(jobId: JobId | null): JobState | null {
  const backend = useBackend();
  const [state, setState] = useState<{ id: JobId; job: JobState } | null>(null);

  useEffect(() => {
    if (!jobId) return;
    return backend.onJobEvent((e) => {
      if (e.id !== jobId) return;
      setState((prev) => {
        const job = prev?.id === jobId ? prev.job : START;
        if (e.kind === "progress") return { id: jobId, job: { ...job, progress: e } };
        if (e.kind === "result")
          return { id: jobId, job: { ...job, status: "succeeded", result: e.result } };
        return {
          id: jobId,
          job: { ...job, status: e.code === "cancelled" ? "cancelled" : "failed", error: e },
        };
      });
    });
  }, [backend, jobId]);

  if (!jobId) return null;
  return state?.id === jobId ? state.job : START;
}
