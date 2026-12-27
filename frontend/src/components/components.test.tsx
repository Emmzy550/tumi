import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ApiError } from "../api";
import type { AuditT, TurnT } from "../types";
import { GatewayTimeline, Transcript } from "./calls";
import { ConfidenceChip, DeniedState, EmptyState, EnvBadge, ErrorState, StatTile, StatusChip } from "./ui";
import { PhoneCall } from "lucide-react";

describe("ConfidenceChip", () => {
  it.each([
    [0.94, "Heard 94%", "t-chip--success"],
    [0.85, "Heard 85%", "t-chip--success"],
    [0.71, "Heard 71%", "t-chip--warning"],
    [0.6, "Heard 60%", "t-chip--warning"],
    [0.42, "Heard 42%", "t-chip--danger"],
  ])("shows %s as %s", (value, text, cls) => {
    render(<ConfidenceChip value={value} />);
    expect(screen.getByText(text)).toHaveClass(cls);
  });
  it("labels typed simulator turns", () => {
    render(<ConfidenceChip value={null} typed />);
    expect(screen.getByText("Typed (simulator)")).toHaveClass("t-chip--outline");
  });
});

describe("StatTile", () => {
  it("never shows a placeholder number when nothing is stored", () => {
    render(<StatTile label="Promises recorded" value={null} meta="ignored" />);
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.getByText("None recorded yet")).toBeInTheDocument();
    expect(screen.queryByText("ignored")).not.toBeInTheDocument();
  });
  it("shows a real zero as zero", () => {
    render(<StatTile label="Handovers" value={0} meta="Since 00:00" />);
    expect(screen.getByText("0")).toBeInTheDocument();
  });
});

describe("Status never by colour alone", () => {
  it.each(["kept", "upcoming", "missed", "allowed", "denied", "draft", "reviewed", "recorded", "handed_over", "dropped"])("%s has a word", (s) => {
    const { container } = render(<StatusChip status={s} />);
    expect(container.textContent?.trim().length).toBeGreaterThan(2);
  });
  it("environment badge says Mock, Live or Disconnected", () => {
    const { rerender } = render(<EnvBadge mode="mock" />);
    expect(screen.getByRole("status")).toHaveTextContent("Mock");
    rerender(<EnvBadge mode="live" />);
    expect(screen.getByRole("status")).toHaveTextContent("Live");
    rerender(<EnvBadge mode="live" disconnected />);
    expect(screen.getByRole("status")).toHaveTextContent("Disconnected");
  });
});

describe("States", () => {
  it("error state is announced", () => {
    render(<EmptyState variant="error" icon={PhoneCall} title="Couldn't load" body="Try again" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load");
  });
  it("permission denied names the role that has access", () => {
    render(<DeniedState roles={["Admin", "Supervisor"]} />);
    expect(screen.getByText("You don't have access")).toBeInTheDocument();
    expect(screen.getByText(/Admin or Supervisor role/)).toBeInTheDocument();
  });
  it("403 errors render as permission denied", () => {
    render(<ErrorState error={new ApiError(403, "no", ["Admin"])} what="rules" />);
    expect(screen.getByText(/needs the Admin role/)).toBeInTheDocument();
  });
});

const turn = (over: Partial<TurnT>): TurnT => ({
  id: 1, seq: 1, speaker: "agent", lang: "ny", text: "Muli bwanji, ndine Tumi.", gloss: "Hello, I'm Tumi.",
  confidence: null, typed: false, line_key: "greeting", review_status: "draft", step: "verify", staff_name: null,
  at: "2026-11-20T10:00:00Z", ...over,
});

describe("Transcript", () => {
  it("puts the original line first, English beneath, tagged by language", () => {
    render(<Transcript turns={[turn({}), turn({ id: 2, speaker: "caller", text: "Ndalipira kale", gloss: null, confidence: 0.92, line_key: null, review_status: null })]} />);
    const log = screen.getByRole("log");
    expect(log).toBeInTheDocument();
    expect(screen.getByText("Muli bwanji, ndine Tumi.")).toHaveAttribute("lang", "ny");
    expect(screen.getByText("Hello, I'm Tumi.")).toHaveAttribute("lang", "en");
    expect(screen.getByText("Draft line")).toBeInTheDocument();
    expect(screen.getByText("Heard 92%")).toBeInTheDocument();
  });
  it("omits the gloss for English lines", () => {
    render(<Transcript turns={[turn({ lang: "en", text: "Hello, I'm Tumi.", gloss: null })]} />);
    expect(screen.getAllByText("Hello, I'm Tumi.")).toHaveLength(1);
  });
});

describe("GatewayTimeline", () => {
  it("shows allowed and denied decisions with reasons", () => {
    const base: AuditT = { id: 1, at: "2026-11-20T10:00:00Z", kind: "gateway", actor_type: "agent", actor_name: "Tumi", call_id: "CALL-1", op: "verify_caller", allowed: true, summary: "Matched.", details: {} };
    render(<GatewayTimeline items={[base, { ...base, id: 2, op: "issue_unlock_code", allowed: false, summary: "Account not paid up. Rule: unlock only when paid up." }]} />);
    expect(screen.getByText("Allowed")).toBeInTheDocument();
    expect(screen.getByText("Denied")).toBeInTheDocument();
    expect(screen.getByText(/unlock only when paid up/)).toBeInTheDocument();
  });
});
