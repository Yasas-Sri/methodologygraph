import { create } from "zustand";
import type { Backend, JobEvent, JobId, Unsubscribe } from "../../lib/backend/Backend";

export interface JobState {
  status: "running" | "succeeded" | "failed" | "cancelled";
  progress: Extract<JobEvent, { kind: "progress" }> | null;
  result: Record<string, unknown> | null;
  error: Extract<JobEvent, { kind: "error" }> | null;
}

const START: JobState = { status: "running", progress: null, result: null, error: null };

function reduce(job: JobState, e: JobEvent): JobState {
  if (e.kind === "progress") return { ...job, progress: e };
  if (e.kind === "result") return { ...job, status: "succeeded", result: e.result };
  return { ...job, status: e.code === "cancelled" ? "cancelled" : "failed", error: e };
}

/** Latest state of every job seen since startup, by id. */
export const useJobsStore = create<{ jobs: Record<JobId, JobState> }>(() => ({ jobs: {} }));

/** Subscribe once, before any job starts (App does), so no event is missed even when a job
 * ends before the component that started it subscribes. */
export function trackJobs(backend: Backend): Unsubscribe {
  return backend.onJobEvent((e) =>
    useJobsStore.setState((s) => ({
      jobs: { ...s.jobs, [e.id]: reduce(s.jobs[e.id] ?? START, e) },
    })),
  );
}

/** Follow one job (architecture.md §5): latest progress, then its result or error. */
export function useJob(jobId: JobId | null): JobState | null {
  const job = useJobsStore((s) => (jobId ? s.jobs[jobId] : undefined));
  if (!jobId) return null;
  return job ?? START;
}
