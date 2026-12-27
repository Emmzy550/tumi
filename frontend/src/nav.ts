/**
 * Where to go after signing in. Only paths on this site are allowed; anything
 * else (other sites, protocol-relative "//host", "javascript:", backslash
 * tricks) falls back to Today.
 */
export function safeNext(raw: string | null | undefined, origin: string = window.location.origin): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return "/";
  try {
    // The URL parser also strips tabs and newlines, so "/\t/evil" is caught by the origin check.
    const url = new URL(raw, origin);
    if (url.origin !== origin) return "/";
    if (url.pathname === "/login") return "/";
    return url.pathname + url.search + url.hash;
  } catch {
    return "/";
  }
}
