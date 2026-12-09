// PDF panel (docs/ui-spec.md §5): continuous scroll, zoom, text layer, evidence highlighting.

import { Minus, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Evidence, Graph } from "../../lib/types/generated/graph";
import { ownerOf, useReaderStore } from "../reader/readerStore";
import { type Rect, type TextRun, locateQuote, toRuns } from "./locateQuote";
import { type PDFDocumentProxy, type PDFPageProxy, TextLayer, loadPdf } from "./pdfjs";

interface Highlight {
  evidence: Evidence;
  page: number;
  region: Rect | null;
  rects: Rect[];
}

const ZOOMS = [0.5, 0.75, 1, 1.25, 1.5, 2];

/** `graph` is null before a project has one: the PDF still shows, with nothing to highlight. */
export function PdfViewer({ bytes, graph }: { bytes: Uint8Array; graph: Graph | null }) {
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [zoom, setZoom] = useState(2); // index into ZOOMS
  const [highlight, setHighlight] = useState<Highlight | null>(null);
  const runsCache = useRef(new Map<number, Promise<TextRun[]>>());
  const scroller = useRef<HTMLDivElement>(null);
  const { focusedEvidenceId, focusSeq, setLocated, select, pdfJump } = useReaderStore();
  const scale = ZOOMS[zoom] ?? 1;

  useEffect(() => {
    let cancelled = false;
    runsCache.current.clear();
    const task = loadPdf(bytes);
    task.promise.then(
      (d) => !cancelled && setDoc(d),
      (e: unknown) => !cancelled && setError(String(e)),
    );
    return () => {
      cancelled = true;
      void task.destroy();
    };
  }, [bytes]);

  const runsFor = useMemo(
    () => (n: number) => {
      let p = runsCache.current.get(n);
      if (!p && doc) {
        p = doc
          .getPage(n)
          .then(async (page) => toRuns((await page.getTextContent()).items, page.view[3] ?? 0));
        runsCache.current.set(n, p);
      }
      return p ?? Promise.resolve([]);
    },
    [doc],
  );

  // ui-spec §5: scroll to the page, draw the block rectangle, search the text for the quote.
  useEffect(() => {
    const evidence = graph?.evidence.find((e) => e.id === focusedEvidenceId);
    if (!doc || !evidence) return;
    const page = evidence.page ?? evidence.bbox?.page ?? null;
    let cancelled = false;
    void (page === null ? Promise.resolve(null) : runsFor(page)).then((runs) => {
      if (cancelled) return;
      if (page === null || runs === null) {
        setHighlight(null); // step 5: location unknown, don't scroll
        setLocated("unknown");
        return;
      }
      const match = locateQuote(runs, evidence.quote, evidence.bbox);
      setHighlight({ evidence, page, region: evidence.bbox ?? null, rects: match?.rects ?? [] });
      setLocated(match ? "found" : evidence.bbox ? "approximate" : "unknown");
    });
    return () => {
      cancelled = true;
    };
  }, [doc, graph, focusedEvidenceId, focusSeq, runsFor, setLocated]);

  // Scroll after the overlay is drawn at the current zoom.
  useEffect(() => {
    if (!highlight) return;
    const el =
      scroller.current?.querySelector<HTMLElement>(
        `[data-page="${highlight.page}"] [data-highlight] > *`,
      ) ?? scroller.current?.querySelector<HTMLElement>(`[data-page="${highlight.page}"]`);
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlight, focusSeq]);

  // Outline clicks.
  useEffect(() => {
    const box = scroller.current;
    const pageEl = box?.querySelector<HTMLElement>(`[data-page="${pdfJump?.page}"]`);
    if (!box || !pageEl || !pdfJump) return;
    box.scrollTo({
      top: pageEl.offsetTop - box.offsetTop + pdfJump.y * scale - 12,
      behavior: "smooth",
    });
  }, [pdfJump, scale]);

  if (error) return <p className="p-4 text-sm text-red-700">Could not open the PDF: {error}</p>;
  if (!doc) return <p className="p-4 text-sm text-neutral-500">Loading PDF…</p>;

  const onRegionClick = () => {
    const owner = highlight && graph && ownerOf(graph, highlight.evidence.id);
    if (owner) select(owner);
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-1 border-b bg-white px-2 py-1 text-sm">
        <span className="text-neutral-600">{doc.numPages} pages</span>
        <button
          type="button"
          aria-label="Zoom out"
          className="ml-auto rounded p-1 hover:bg-neutral-100 disabled:opacity-40"
          disabled={zoom === 0}
          onClick={() => setZoom((z) => z - 1)}
        >
          <Minus className="size-4" />
        </button>
        <span className="w-12 text-center tabular-nums">{Math.round(scale * 100)}%</span>
        <button
          type="button"
          aria-label="Zoom in"
          className="rounded p-1 hover:bg-neutral-100 disabled:opacity-40"
          disabled={zoom === ZOOMS.length - 1}
          onClick={() => setZoom((z) => z + 1)}
        >
          <Plus className="size-4" />
        </button>
      </div>
      <div ref={scroller} className="min-h-0 flex-1 overflow-auto bg-neutral-200 p-3">
        {Array.from({ length: doc.numPages }, (_, i) => (
          <PdfPage
            key={i + 1}
            doc={doc}
            number={i + 1}
            scale={scale}
            highlight={highlight?.page === i + 1 ? highlight : null}
            onHighlightClick={onRegionClick}
          />
        ))}
      </div>
    </div>
  );
}

function PdfPage(props: {
  doc: PDFDocumentProxy;
  number: number;
  scale: number;
  highlight: Highlight | null;
  onHighlightClick: () => void;
}) {
  const { doc, number, scale, highlight, onHighlightClick } = props;
  const canvas = useRef<HTMLCanvasElement>(null);
  const text = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);

  useEffect(() => {
    let cancelled = false;
    let page: PDFPageProxy | null = null;
    let cancelRender = () => {};
    void doc.getPage(number).then(async (p) => {
      page = p;
      if (cancelled || !canvas.current || !text.current) return;
      const viewport = p.getViewport({ scale });
      const ratio = window.devicePixelRatio || 1;
      canvas.current.width = Math.floor(viewport.width * ratio);
      canvas.current.height = Math.floor(viewport.height * ratio);
      setSize({ width: viewport.width, height: viewport.height });
      const task = p.render({
        canvas: canvas.current,
        viewport,
        transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
      });
      cancelRender = () => task.cancel();
      text.current.replaceChildren();
      text.current.style.setProperty("--scale-factor", String(scale));
      const layer = new TextLayer({
        textContentSource: p.streamTextContent(),
        container: text.current,
        viewport,
      });
      await Promise.all([task.promise, layer.render()]).catch(() => {}); // cancelled on zoom/unmount
    });
    return () => {
      cancelled = true;
      cancelRender();
      page?.cleanup();
    };
  }, [doc, number, scale]);

  const box = (r: Rect) => ({
    left: r.x0 * scale,
    top: r.y0 * scale,
    width: (r.x1 - r.x0) * scale,
    height: (r.y1 - r.y0) * scale,
  });

  return (
    <div
      data-page={number}
      className="relative mx-auto mb-3 bg-white shadow"
      style={
        size
          ? { width: size.width, height: size.height }
          : { height: 792 * scale, width: 612 * scale }
      }
    >
      <canvas ref={canvas} className="absolute inset-0 h-full w-full" />
      <div ref={text} className="textLayer" />
      {highlight && (
        <div data-highlight className="contents">
          {highlight.region && (
            <button
              type="button"
              aria-label="Select the node this evidence belongs to"
              className="absolute rounded-sm bg-sky-400/15 outline outline-sky-500/60"
              style={box(highlight.region)}
              onClick={onHighlightClick}
            />
          )}
          {highlight.rects.map((r, i) => (
            <button
              key={i}
              type="button"
              tabIndex={-1}
              aria-hidden
              data-testid="quote-mark"
              className="absolute bg-yellow-300/50 mix-blend-multiply"
              style={box(r)}
              onClick={onHighlightClick}
            />
          ))}
        </div>
      )}
    </div>
  );
}
