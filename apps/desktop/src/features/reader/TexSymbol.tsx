import "katex/dist/katex.min.css";
import katex from "katex";

/** Inline KaTeX. Symbols come from extracted graphs, so `trust` stays off (no \href, \url, …). */
export function TexSymbol({ tex }: { tex: string }) {
  const html = katex.renderToString(tex, {
    throwOnError: false,
    trust: false,
    output: "htmlAndMathml",
  });
  return <span className="whitespace-nowrap" dangerouslySetInnerHTML={{ __html: html }} />;
}
