// In-thread ELK for tests (jsdom has no Web Workers).
import ElkBundled from "elkjs/lib/elk.bundled.js";
import { makeLayout } from "../features/reader/layout";

const elk = new ElkBundled();
export const syncLayout = makeLayout(() => elk);
