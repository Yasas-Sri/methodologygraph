import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { EDGE_TAG } from "./encoding";
import { Legend } from "./Legend";

test("the legend explains every marker and edge style the canvas uses", () => {
  render(<Legend />);
  const legend = screen.getByRole("group", { name: "Legend" });
  for (const text of [
    "★",
    "New in this paper",
    "Reused from prior work",
    "Details the paper doesn't give",
    "unsupported",
    "Inferred, not stated outright",
    "Baseline",
    "Added by you",
    "training",
    "inference",
    "Data flow",
    "Inferred edge",
    "×2",
  ]) {
    expect(legend).toHaveTextContent(text);
  }
  for (const [type, tag] of Object.entries(EDGE_TAG)) {
    if (type !== "data_flow") expect(legend).toHaveTextContent(tag);
  }
});
