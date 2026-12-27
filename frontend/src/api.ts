// Thin fetch wrapper. The session lives in an HttpOnly cookie; no token or
// secret is ever held in JavaScript.

export class ApiError extends Error {
  status: number;
  roles: string[];
  constructor(status: number, message: string, roles: string[] = []) {
    super(message);
    this.status = status;
    this.roles = roles;
  }
  get denied() {
    return this.status === 403;
  }
  get signedOut() {
    return this.status === 401;
  }
}

type Json = Record<string, unknown> | unknown[];

let onSignedOut: (() => void) | null = null;
export function setSignedOutHandler(fn: () => void) {
  onSignedOut = fn;
}

async function request<T>(method: string, path: string, body?: Json | FormData): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      credentials: "same-origin",
      headers: body && !(body instanceof FormData) ? { "Content-Type": "application/json" } : undefined,
      body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "The server didn't respond. Check your connection and try again.");
  }
  if (res.ok) {
    const type = res.headers.get("content-type") ?? "";
    return (type.includes("application/json") ? res.json() : res.text()) as Promise<T>;
  }
  let message = "Something went wrong. Nothing was changed.";
  let roles: string[] = [];
  try {
    const data = await res.json();
    const detail = data?.detail;
    if (typeof detail === "string") message = detail;
    else if (detail && typeof detail === "object" && "message" in detail) {
      message = String(detail.message);
      roles = Array.isArray(detail.roles) ? detail.roles : [];
    } else if (Array.isArray(detail)) {
      message = "Check the highlighted fields and try again.";
    }
  } catch {
    /* non-JSON error */
  }
  if (res.status === 401 && path !== "/auth/login") onSignedOut?.();
  throw new ApiError(res.status, message, roles);
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: Json | FormData) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body: Json) => request<T>("PUT", path, body),
  patch: <T>(path: string, body: Json) => request<T>("PATCH", path, body),
  del: <T>(path: string) => request<T>("DELETE", path),
};

export function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}
