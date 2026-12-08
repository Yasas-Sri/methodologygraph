// The only module that loads pdf.js in the app (mocked in jsdom tests, which have no canvas).
import { GlobalWorkerOptions, TextLayer, getDocument } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import "pdfjs-dist/web/pdf_viewer.css";

GlobalWorkerOptions.workerSrc = workerUrl;

export type { PDFDocumentProxy, PDFPageProxy } from "pdfjs-dist";
export { TextLayer };

/** pdf.js transfers the buffer to its worker, so it gets a copy. `destroy()` stops the worker. */
export const loadPdf = (bytes: Uint8Array) => getDocument({ data: bytes.slice() });
