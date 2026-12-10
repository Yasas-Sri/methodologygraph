/**
 * architecture.md §12: a base URL whose host isn't localhost / 127.0.0.1 / ::1 is remote, so
 * paper text would leave this machine. An unparsable URL is not flagged (the form rejects it).
 */
export function isRemote(baseUrl: string): boolean {
  let host: string;
  try {
    host = new URL(baseUrl).hostname;
  } catch {
    return false;
  }
  return !(host === "localhost" || host === "[::1]" || /^127(\.\d{1,3}){3}$/.test(host));
}

export function hostOf(baseUrl: string): string {
  try {
    return new URL(baseUrl).host;
  } catch {
    return baseUrl;
  }
}
