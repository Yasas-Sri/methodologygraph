/* GENERATED from schemas/worker-protocol.schema.json — do not edit. Run scripts/gen_types.sh. */

/**
 * One JSON object per line (JSON Lines) over the Python worker's stdin/stdout. Rust sends requests; the worker sends events. stderr is free-form logs only. See docs/architecture.md section 5.
 */
export type WorkerMessage = Request | Progress | Result | Error;
export type Request = {
  kind: "request";
  id: RequestId;
  method: "health" | "parse_document" | "extract_graph" | "test_provider" | "cancel" | "shutdown";
  params: {
    [k: string]: unknown;
  };
};
export type RequestId = string;

export interface Progress {
  kind: "progress";
  id: RequestId;
  stage: string;
  current: number;
  total: number | null;
  message: string;
}
export interface Result {
  kind: "result";
  id: RequestId;
  result: {
    [k: string]: unknown;
  };
}
export interface Error {
  kind: "error";
  id: RequestId;
  code:
    | "bad_request"
    | "file_not_found"
    | "pdf_encrypted"
    | "pdf_no_text"
    | "parser_failed"
    | "provider_unreachable"
    | "provider_error"
    | "invalid_model_output"
    | "cancelled"
    | "internal";
  message: string;
  retryable: boolean;
  details?: {
    [k: string]: unknown;
  };
}
