/** "paper.pdf" or "/a/b/My Paper.PDF" → "My Paper". */
export function nameFromPath(path: string): string {
  const file = path.split(/[\\/]/).pop() ?? path;
  return file.replace(/\.pdf$/i, "") || "Untitled";
}
