import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { BackendProvider } from "./BackendProvider";
import { useBackend } from "./backendContext";
import { MockBackend } from "./mock/MockBackend";

function Probe() {
  return <span>{useBackend() instanceof MockBackend ? "mock" : "other"}</span>;
}

test("useBackend returns the provided backend", () => {
  render(
    <BackendProvider backend={new MockBackend()}>
      <Probe />
    </BackendProvider>,
  );
  expect(screen.getByText("mock")).toBeInTheDocument();
});

test("useBackend outside a provider throws", () => {
  expect(() => render(<Probe />)).toThrow("BackendProvider");
});
