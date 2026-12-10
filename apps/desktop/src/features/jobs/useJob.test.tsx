import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, test, vi } from "vitest";
import type { JobEvent } from "../../lib/backend/Backend";
import { BackendProvider } from "../../lib/backend/BackendProvider";
import { MockBackend } from "../../lib/backend/mock/MockBackend";
import { useJob } from "./useJob";

function setup(jobId: string | null) {
  const backend = new MockBackend();
  let emit: (e: JobEvent) => void = () => {};
  const unsubscribe = vi.fn();
  vi.spyOn(backend, "onJobEvent").mockImplementation((cb: (e: JobEvent) => void) => {
    emit = cb;
    return unsubscribe;
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <BackendProvider backend={backend}>{children}</BackendProvider>
  );
  const hook = renderHook(({ id }) => useJob(id), { wrapper, initialProps: { id: jobId } });
  return { hook, emit: (e: JobEvent) => act(() => emit(e)), unsubscribe };
}

test("tracks progress then the result, ignoring other jobs", () => {
  const { hook, emit } = setup("job_1");
  expect(hook.result.current?.status).toBe("running");
  emit({
    kind: "progress",
    id: "job_1",
    stage: "parse",
    current: 2,
    total: 5,
    message: "page 2/5",
  });
  emit({ kind: "progress", id: "job_9", stage: "parse", current: 4, total: 5, message: "other" });
  expect(hook.result.current?.progress?.message).toBe("page 2/5");
  emit({ kind: "result", id: "job_1", result: { warnings: 0 } });
  expect(hook.result.current).toMatchObject({ status: "succeeded", result: { warnings: 0 } });
});

test("errors and cancellation", () => {
  const { hook, emit } = setup("job_1");
  emit({ kind: "error", id: "job_1", code: "cancelled", message: "Cancelled.", retryable: true });
  expect(hook.result.current?.status).toBe("cancelled");
  hook.rerender({ id: "job_2" });
  expect(hook.result.current?.status).toBe("running");
  emit({ kind: "error", id: "job_2", code: "internal", message: "worker exited", retryable: true });
  expect(hook.result.current).toMatchObject({
    status: "failed",
    error: { message: "worker exited" },
  });
});

test("no job, no subscription; unsubscribes on unmount", () => {
  const { hook, unsubscribe } = setup(null);
  expect(hook.result.current).toBeNull();
  hook.rerender({ id: "job_1" });
  hook.unmount();
  expect(unsubscribe).toHaveBeenCalled();
});
