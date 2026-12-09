/** Message and code of a backend failure (Tauri `{code, message}`, or any thrown value). */
export function backendError(e: unknown): { code: string | null; message: string } {
  if (typeof e === "object" && e !== null && "message" in e) {
    return {
      code: "code" in e && typeof e.code === "string" ? e.code : null,
      message: String(e.message),
    };
  }
  return { code: null, message: String(e) };
}
