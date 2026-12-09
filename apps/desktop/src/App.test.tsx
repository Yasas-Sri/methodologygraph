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

/** Render the app and open the HyRe sample from the library. */
async function openHyre(backend = new MockBackend()) {
  render(
    <BackendProvider backend={backend}>
      <App layout={syncLayout} />
    </BackendProvider>,
  );
  const card = await screen.findByRole("listitem", { name: /^HyRe:/ });
  fireEvent.click(within(card).getByRole("button", { name: "Open" }));
  await screen.findByText("Hybrid first-stage retrieval");
  return backend;
}

test("opens a project from the library and shows its graph", async () => {
  await openHyre();
  expect(screen.getByRole("heading", { name: "MethodGraph" })).toBeInTheDocument();
});

test("clicking a node shows it in the inspector", async () => {
  await openHyre();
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
  await openHyre();
  fireEvent.click(screen.getByRole("tab", { name: "Reproducibility" }));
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

test("importing a PDF opens it with no graph; Build manually creates revision 1", async () => {
  const backend = new MockBackend();
  render(
    <BackendProvider backend={backend}>
      <App layout={syncLayout} />
    </BackendProvider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: "New project" }));

  const empty = await screen.findByRole("region", { name: "No graph yet" });
  expect(screen.getByRole("region", { name: "PDF" })).toBeInTheDocument();
  expect(within(empty).getByRole("button", { name: "Run extraction" })).toBeDisabled();
  fireEvent.click(within(empty).getByRole("button", { name: "Build manually" }));

  await waitFor(() => expect(screen.queryByRole("region", { name: "No graph yet" })).toBeNull());
  expect(screen.getByRole("tab", { name: "Graph" })).toBeInTheDocument();
  expect(screen.getByText(/The graph is empty/)).toBeInTheDocument();
  const [created] = (await backend.listProjects()).filter((p) => p.id.startsWith("p_mock"));
  const { graph } = await backend.openProject(created.id);
  expect(graph?.revision).toMatchObject({ number: 1, reason: "manual_creation" });
  expect(graph?.nodes).toEqual([]);
});

test("back to the library closes the project", async () => {
  const backend = await openHyre();
  const close = vi.spyOn(backend, "closeProject");
  fireEvent.click(screen.getByRole("button", { name: "← Library" }));
  expect(await screen.findByRole("list", { name: "Projects" })).toBeInTheDocument();
  expect(close).toHaveBeenCalledWith("hyre_sample");
});
