import { describe, expect, it } from "vitest";
import { safeNext } from "./nav";

const ORIGIN = "http://tumi.local";

describe("safeNext: only internal paths after sign-in", () => {
  it.each([
    ["/handovers", "/handovers"],
    ["/calls/CALL-7F3A?tab=x#gateway", "/calls/CALL-7F3A?tab=x#gateway"],
    ["/settings?tab=team", "/settings?tab=team"],
  ])("keeps %s", (raw, expected) => {
    expect(safeNext(raw, ORIGIN)).toBe(expected);
  });

  it.each([
    null, undefined, "", "handovers", "//evil.example", "//evil.example/path", "/\\evil.example",
    "https://evil.example/x", "javascript:alert(1)", "/\t/evil.example", "/login", "/login?next=/handovers",
  ])("falls back to Today for %s", (raw) => {
    expect(safeNext(raw as string | null | undefined, ORIGIN)).toBe("/");
  });
});
