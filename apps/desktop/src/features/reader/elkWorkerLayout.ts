// The app's layout: ELK running in a Web Worker so large graphs don't block the UI.
import ElkConstructor, { type ELK } from "elkjs/lib/elk-api";
import elkWorkerUrl from "elkjs/lib/elk-worker.min.js?url";
import { makeLayout } from "./layout";

let elk: ELK | undefined;

export const workerLayout = makeLayout(() => {
  elk ??= new ElkConstructor({ workerFactory: () => new Worker(elkWorkerUrl) });
  return elk;
});
