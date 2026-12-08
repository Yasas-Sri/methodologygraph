/* GENERATED from schemas/document.schema.json — do not edit. Run scripts/gen_types.sh. */

/**
 * This interface was referenced by `Document`'s JSON-Schema
 * via the `definition` "id".
 */
export type Id = string;

/**
 * Parser-independent representation of a paper. Every parser adapter must emit this. Evidence records point into blocks by id.
 */
export interface Document {
  schema_version: "1.0";
  document_id: Id;
  source: {
    kind: "pdf" | "latex" | "text";
    sha256: string;
    filename: string;
    page_count: number | null;
    /**
     * false for image-only PDFs (no OCR in MVP)
     */
    text_extractable?: boolean;
  };
  parser: {
    name: string;
    version: string;
    options?: {
      [k: string]: unknown;
    };
  };
  metadata: {
    title: string | null;
    authors: string[];
    abstract: string | null;
    year?: number | null;
    arxiv_id?: string | null;
    doi?: string | null;
  };
  sections: {
    id: Id;
    heading: string;
    /**
     * e.g. '3.2' if printed
     */
    number: string | null;
    level: number;
    parent_id: Id | null;
    /**
     * Coarse role guess used to rank passages for extraction.
     */
    role:
      | "abstract"
      | "introduction"
      | "related_work"
      | "method"
      | "experiments"
      | "results"
      | "discussion"
      | "conclusion"
      | "appendix"
      | "references"
      | "other";
    block_ids: Id[];
  }[];
  blocks: {
    id: Id;
    kind:
      | "paragraph"
      | "heading"
      | "equation"
      | "caption"
      | "table"
      | "figure"
      | "list_item"
      | "footnote"
      | "reference"
      | "other";
    text: string;
    /**
     * Equation source when the parser recovers it
     */
    latex?: string | null;
    section_id: Id | null;
    page: number | null;
    bbox: {
      page: number;
      x0: number;
      y0: number;
      x1: number;
      y1: number;
    } | null;
    /**
     * e.g. 'Figure 2', 'Eq. (3)', 'Table 1'
     */
    label?: string | null;
  }[];
  warnings: {
    code: string;
    message: string;
    page?: number | null;
  }[];
}
