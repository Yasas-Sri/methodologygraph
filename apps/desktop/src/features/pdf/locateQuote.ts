// Find an evidence quote in a page's text runs (docs/ui-spec.md §5, steps 2–4). Pure, so it is
// tested against the real PDF in Node; the viewer only draws the rectangles it returns.

/** A pdf.js text item in page points, top-left origin (like evidence bboxes). */
export interface TextRun {
  str: string;
  hasEOL: boolean;
  x: number;
  /** Top edge. */
  y: number;
  width: number;
  height: number;
}

export interface Rect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface QuoteMatch {
  /** One rectangle per text run the match touches, in page points (top-left origin). */
  rects: Rect[];
  /** The matched text, normalized. */
  text: string;
  /** Only the first 60 characters matched. */
  partial: boolean;
  /** Found inside the evidence bbox (false = elsewhere on the page). */
  inRegion: boolean;
}

interface PdfTextItem {
  str: string;
  hasEOL: boolean;
  transform: number[];
  width: number;
  height: number;
}

export function toRuns(items: readonly unknown[], pageHeight: number): TextRun[] {
  return items
    .filter(
      (i): i is PdfTextItem =>
        typeof i === "object" && i !== null && "str" in i && "transform" in i,
    )
    .filter((i) => i.str.length > 0)
    .map((i) => {
      const height = i.height || Math.abs(i.transform[3] ?? 0);
      return {
        str: i.str,
        hasEOL: i.hasEOL,
        x: i.transform[4] ?? 0,
        y: pageHeight - (i.transform[5] ?? 0) - height,
        width: i.width,
        height,
      };
    });
}

/** NFKC, straight quotes, collapsed whitespace — the same rules as quote verification (E7). */
export function normalizeText(s: string): string {
  return s
    .normalize("NFKC")
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/\s+/g, " ")
    .trim();
}

/** Normalized text of the runs plus, for each character, which run and offset it came from. */
function stream(runs: readonly TextRun[]) {
  let text = "";
  const at: { run: number; offset: number }[] = [];
  runs.forEach((run, r) => {
    const chars = [...normalizeText(run.str)];
    if (text.length > 0 && chars.length > 0 && !text.endsWith(" ")) {
      text += " "; // runs are lines or fragments; reportlab/LaTeX wrap at spaces
      at.push({ run: r, offset: -1 });
    }
    chars.forEach((c, offset) => {
      text += c;
      at.push({ run: r, offset });
    });
  });
  return { text, at };
}

function rectsFor(
  runs: readonly TextRun[],
  at: { run: number; offset: number }[],
  start: number,
  end: number,
) {
  const spans = new Map<number, [number, number]>();
  for (let i = start; i < end; i++) {
    const pos = at[i];
    if (!pos || pos.offset < 0) continue;
    const span = spans.get(pos.run);
    spans.set(pos.run, span ? [span[0], pos.offset + 1] : [pos.offset, pos.offset + 1]);
  }
  return [...spans.entries()].map(([r, [a, b]]): Rect => {
    const run = runs[r] as TextRun;
    // Proportional estimate of where the characters sit inside the run.
    const len = [...normalizeText(run.str)].length || 1;
    return {
      x0: run.x + (run.width * a) / len,
      x1: run.x + (run.width * b) / len,
      y0: run.y,
      y1: run.y + run.height * 1.2,
    };
  });
}

function search(runs: readonly TextRun[], quote: string): Omit<QuoteMatch, "inRegion"> | null {
  const { text, at } = stream(runs);
  for (const [needle, partial] of [
    [quote, false],
    [quote.slice(0, 60).trim(), true],
  ] as const) {
    if (!needle) continue;
    const start = text.indexOf(needle);
    if (start >= 0) {
      const end = start + needle.length;
      return { rects: rectsFor(runs, at, start, end), text: text.slice(start, end), partial };
    }
  }
  return null;
}

const overlaps = (run: TextRun, r: Rect, slack = 2) =>
  run.y + run.height >= r.y0 - slack &&
  run.y <= r.y1 + slack &&
  run.x + run.width >= r.x0 - slack &&
  run.x <= r.x1 + slack;

/** Search inside `region` (the evidence bbox) first, then the whole page. */
export function locateQuote(
  runs: readonly TextRun[],
  quote: string,
  region?: Rect | null,
): QuoteMatch | null {
  const q = normalizeText(quote);
  if (region) {
    const hit = search(
      runs.filter((r) => overlaps(r, region)),
      q,
    );
    if (hit) return { ...hit, inRegion: true };
  }
  const hit = search(runs, q);
  return hit ? { ...hit, inRegion: false } : null;
}
