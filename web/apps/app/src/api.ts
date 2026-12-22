export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

/** Every call goes to the local Crux server's versioned API. A body means POST. */
export async function api<T = any>(path: string, body?: unknown): Promise<T> {
  const init: RequestInit = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let res: Response;
  try { res = await fetch("/api/v1" + path, init); } catch { throw new ApiError("The Crux server cannot be reached.", 0); }
  let data: any = null;
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) throw new ApiError((data && data.error) || `The server answered with code ${res.status}.`, res.status);
  return data as T;
}
export const enc = encodeURIComponent;
export const message = (e: unknown) => (e instanceof ApiError ? e.message : String(e));
