import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeAll, expect, test, vi } from "vitest";
import App from "./App";
import { BackendProvider } from "./lib/backend/BackendProvider";
import { MockBackend } from "./lib/backend/mock/MockBackend";
import { useReaderStore } from "./features/reader/readerStore";
import { installReactFlowMocks } from "./test/reactFlowMocks";
import { syncLayout } from "./test/syncLayout";

beforeAll(installReactFlowMocks);
// jsdom has no canvas; the PDF itself is covered by locateQuote.test.ts and Playwright.
vi.mock("./features/pdf/pdfjs", () => ({
  TextLayer: vi.fn(),
  loadPdf: () => ({ promise: new Promise(() => {}), destroy: async () => {} }),
}));

test("opens the first project and shows its graph", async () => {
  render(
    <BackendProvider backend={new MockBackend()}>
      <App layout={syncLayout} />
    </BackendProvider>,
  );
  expect(screen.getByRole("heading", { name: "MethodGraph" })).toBeInTheDocument();
  expect(await screen.findByText("Hybrid first-stage retrieval")).toBeInTheDocument();
});

test("clicking a node shows it in the inspector", async () => {
  render(
    <BackendProvider backend={new MockBackend()}>
      <App layout={syncLayout} />
    </BackendProvider>,
  );
  await screen.findByText("Hybrid first-stage retrieval");
  const node = document.querySelector(
    '[data-id="prep_passage_split"].react-flow__node',
  ) as HTMLElement;
  fireEvent.click(node);
  const inspector = screen.getByRole("complementary", { name: "Inspector" });
  await waitFor(() =>
    expect(within(inspector).getByRole("heading", { level: 2 })).toHaveTextContent(
      "Passage splitting",
    ),
  );
});

test("Reproducibility, Notation and Outline tabs", async () => {
  render(
    <BackendProvider backend={new MockBackend()}>
      <App layout={syncLayout} />
    </BackendProvider>,
  );
  fireEvent.click(await screen.findByRole("tab", { name: "Reproducibility" }));
  expect(screen.getByTestId("checklist-summary")).toHaveTextContent(
    "7 found · 7 partial · 5 not found",
  );
  const panel = screen.getByRole("tabpanel");
  const rows = () => within(panel).getAllByRole("row").length - 1;
  expect(rows()).toBe(19);
  fireEvent.click(screen.getByLabelText("Show only gaps"));
  expect(rows()).toBe(12);

  fireEvent.click(screen.getByRole("tab", { name: "Notation" }));
  expect(screen.getAllByTestId("notation-entry").length).toBeGreaterThan(3);

  fireEvent.click(screen.getByRole("tab", { name: "Outline" }));
  const outline = screen.getByRole("navigation", { name: "Outline" });
  fireEvent.click(within(outline).getByRole("button", { name: /Hybrid First-Stage Retrieval/ }));
  expect(useReaderStore.getState().pdfJump?.page).toBe(1);
  expect(within(outline).getAllByText("method").length).toBeGreaterThan(0);
});

test("?project= opens that project", async () => {
  window.history.pushState({}, "", "/?project=kestrel_sample");
  try {
    render(
      <BackendProvider backend={new MockBackend()}>
        <App layout={syncLayout} />
      </BackendProvider>,
    );
    expect(await screen.findByText(/^Kestrel: Band-Masked/)).toBeInTheDocument();
  } finally {
    window.history.pushState({}, "", "/");
  }
});
