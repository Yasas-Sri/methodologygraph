import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import type { JobEvent } from "../../lib/backend/Backend";
import { MockBackend } from "../../lib/backend/mock/MockBackend";
import { trackJobs, useJob, useJobsStore } from "./useJob";

let emit: (e: JobEvent) => void = () => {};
const unsubscribe = vi.fn();

beforeEach(() => {
  useJobsStore.setState({ jobs: {} });
  const backend = new MockBackend();
  vi.spyOn(backend, "onJobEvent").mockImplementation((cb: (e: JobEvent) => void) => {
    emit = cb;
    return unsubscribe;
  });
  trackJobs(backend);
});

const send = (e: JobEvent) => act(() => emit(e));

test("tracks progress then the result, ignoring other jobs", () => {
  const hook = renderHook(() => useJob("job_1"));
  expect(hook.result.current?.status).toBe("running");
  send({
    kind: "progress",
    id: "job_1",
    stage: "parse",
    current: 2,
    total: 5,
    message: "page 2/5",
  });
  send({ kind: "progress", id: "job_9", stage: "parse", current: 4, total: 5, message: "other" });
  expect(hook.result.current?.progress?.message).toBe("page 2/5");
  send({ kind: "result", id: "job_1", result: { warnings: 0 } });
  expect(hook.result.current).toMatchObject({ status: "succeeded", result: { warnings: 0 } });
});

test("errors and cancellation", () => {
  const hook = renderHook(({ id }) => useJob(id), { initialProps: { id: "job_1" } });
  send({ kind: "error", id: "job_1", code: "cancelled", message: "Cancelled.", retryable: true });
  expect(hook.result.current?.status).toBe("cancelled");
  hook.rerender({ id: "job_2" });
  expect(hook.result.current?.status).toBe("running");
  send({ kind: "error", id: "job_2", code: "internal", message: "worker exited", retryable: true });
  expect(hook.result.current).toMatchObject({
    status: "failed",
    error: { message: "worker exited" },
  });
});

test("a job that ended before anyone followed it still shows its outcome", () => {
  send({ kind: "result", id: "job_3", result: {} });
  expect(renderHook(() => useJob("job_3")).result.current?.status).toBe("succeeded");
  expect(renderHook(() => useJob(null)).result.current).toBeNull();
});
