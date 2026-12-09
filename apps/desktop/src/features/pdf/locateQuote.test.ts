// @vitest-environment node
/// <reference types="node" />
// Acceptance (P0-09): for every evidence item in the HyRe fixture, the quote is found in the
// real PDF's text on the evidence's page. Uses pdf.js in Node (legacy build), no rendering.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { getDocument } from "pdfjs-dist/legacy/build/pdf.mjs";
import { beforeAll, describe, expect, test } from "vitest";
import hyre from "../../../../../fixtures/expected-graphs/hyre-sample.graph.json";
import kestrel from "../../../../../fixtures/expected-graphs/kestrel-sample.graph.json";
import type { Graph } from "../../lib/types/generated/graph";
import { locateQuote, normalizeText, type TextRun, toRuns } from "./locateQuote";

const graph = hyre as unknown as Graph;
const pdfPath = fileURLToPath(
  new URL("../../../../../fixtures/papers/hyre-sample/paper.pdf", import.meta.url),
);
const pages = new Map<number, TextRun[]>();

async function loadPages(path: string, into: Map<number, TextRun[]>): Promise<void> {
  const standardFontDataUrl = fileURLToPath(
    new URL("../../../node_modules/pdfjs-dist/standard_fonts/", import.meta.url),
  );
  const doc = await getDocument({
    data: new Uint8Array(readFileSync(path)),
    standardFontDataUrl,
  }).promise;
  for (let n = 1; n <= doc.numPages; n++) {
    const page = await doc.getPage(n);
    const { height } = page.getViewport({ scale: 1 });
    into.set(n, toRuns((await page.getTextContent()).items, height));
  }
}

beforeAll(() => loadPages(pdfPath, pages));

describe("locateQuote on the HyRe PDF", () => {
  const located = graph.evidence.filter((e) => e.page !== null);

  test("the fixture has evidence on known pages", () => {
    expect(located.length).toBe(graph.evidence.length);
  });

  test.each(located.map((e) => [e.id, e] as const))(
    "%s is found in full inside its bbox on its page",
    (_, ev) => {
      const runs = pages.get(ev.page as number) ?? [];
      const match = locateQuote(runs, ev.quote, ev.bbox);
      expect(match, ev.quote).not.toBeNull();
      expect(match?.partial).toBe(false);
      expect(match?.inRegion).toBe(true);
      expect(match?.text).toBe(normalizeText(ev.quote));
      for (const r of match?.rects ?? []) {
        expect(r.x1).toBeGreaterThan(r.x0);
        expect(r.y0).toBeGreaterThanOrEqual((ev.bbox?.y0 ?? 0) - 4);
        expect(r.y0).toBeLessThanOrEqual((ev.bbox?.y1 ?? 1e9) + 4);
      }
    },
  );

  test("a quote that is not on the page is not found", () => {
    expect(locateQuote(pages.get(1) ?? [], "this sentence is not in the paper")).toBeNull();
  });

  test("falls back to the first 60 characters", () => {
    const ev = graph.evidence.find((e) => e.quote.length > 80);
    if (!ev) throw new Error("fixture needs a long quote");
    const match = locateQuote(
      pages.get(ev.page as number) ?? [],
      `${ev.quote} plus words the parser lost`,
    );
    expect(match?.partial).toBe(true);
  });
});

describe("locateQuote on the Kestrel PDF (reader pilot paper B)", () => {
  const kGraph = kestrel as unknown as Graph;
  const kPages = new Map<number, TextRun[]>();
  beforeAll(() =>
    loadPages(
      fileURLToPath(
        new URL("../../../../../fixtures/papers/kestrel-sample/paper.pdf", import.meta.url),
      ),
      kPages,
    ),
  );

  test.each(kGraph.evidence.map((e) => [e.id, e] as const))(
    "%s is found in full inside its bbox on its page",
    (_, ev) => {
      const match = locateQuote(kPages.get(ev.page as number) ?? [], ev.quote, ev.bbox);
      expect(match?.partial, ev.quote).toBe(false);
      expect(match?.inRegion).toBe(true);
    },
  );
});
