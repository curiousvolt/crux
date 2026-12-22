export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

/** On the Crux website the app talks to the runner on the learner's own computer; served by the runner itself it uses its own address. */
export const isLocal = ["127.0.0.1", "localhost"].includes(location.hostname) && !location.pathname.startsWith("/app");
export const DEFAULT_RUNNER = "http://127.0.0.1:8787";
export function runnerBase(): string {
  if (isLocal) return "";
  try { return localStorage.getItem("crux:runner") || DEFAULT_RUNNER; } catch { return DEFAULT_RUNNER; }
}
export function setRunner(address: string) {
  try { if (address && address !== DEFAULT_RUNNER) localStorage.setItem("crux:runner", address); else localStorage.removeItem("crux:runner"); } catch { /* ignore */ }
}
export const apiUrl = (path: string) => runnerBase() + "/api/v1" + path;

/** Every call goes to the Crux runner's versioned API. A body means POST. */
export async function api<T = any>(path: string, body?: unknown): Promise<T> {
  const init: RequestInit = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let res: Response;
  try { res = await fetch(apiUrl(path), init); } catch { throw new ApiError("The Crux server cannot be reached.", 0); }
  let data: any = null;
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) throw new ApiError((data && data.error) || `The server answered with code ${res.status}.`, res.status);
  return data as T;
}
export const enc = encodeURIComponent;
export const message = (e: unknown) => (e instanceof ApiError ? e.message : String(e));
