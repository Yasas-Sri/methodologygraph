import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeAll, expect, test, vi } from "vitest";
import App from "./App";
import { BackendProvider } from "./lib/backend/BackendProvider";
import { MockBackend } from "./lib/backend/mock/MockBackend";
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
