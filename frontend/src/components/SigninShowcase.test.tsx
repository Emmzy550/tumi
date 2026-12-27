import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GREETINGS, SAMPLE_CALL, SHOWCASE_TIMING as T } from "../content/signinShowcase";
import SigninShowcase, { GreetingLine, SampleCall } from "./SigninShowcase";

const shown = (c: HTMLElement) => c.querySelectorAll(".t-sample__item.is-in").length;
const advance = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("Sample call", () => {
  it("plays one bubble at a time, then the outcome, holds, fades and repeats", () => {
    const { container } = render(<SampleCall still={false} paused={false} />);
    expect(shown(container)).toBe(0);
    advance(T.firstTurnDelay);
    expect(shown(container)).toBe(1);
    advance(T.betweenTurns);
    expect(shown(container)).toBe(2);
    advance(T.betweenTurns);
    expect(shown(container)).toBe(3);
    advance(T.betweenTurns);
    expect(shown(container)).toBe(4); // "Promise recorded"
    expect(container.textContent).toContain("Promise recorded");
    advance(T.holdAtEnd);
    expect(container.querySelector(".t-sample__body.is-fading")).not.toBeNull();
    advance(T.fadeOut);
    expect(shown(container)).toBe(0); // starts again
    expect(container.querySelector(".is-fading")).toBeNull();
  });

  it("is labelled as a sample, not real data", () => {
    const { container } = render(<SampleCall still={false} paused={false} />);
    expect(container.textContent).toContain("Sample call");
    expect(container.textContent).toContain("not real data");
  });

  it("shows the whole conversation, still, for reduced motion", () => {
    const { container } = render(<SampleCall still paused={false} />);
    expect(shown(container)).toBe(SAMPLE_CALL.turns.length + 1);
    advance(20000);
    expect(shown(container)).toBe(SAMPLE_CALL.turns.length + 1);
    expect(container.querySelector(".is-fading")).toBeNull();
  });

  it("holds still while the tab is hidden", () => {
    const { container, rerender } = render(<SampleCall still={false} paused={false} />);
    advance(T.firstTurnDelay);
    rerender(<SampleCall still={false} paused />);
    advance(10000);
    expect(shown(container)).toBe(1);
    rerender(<SampleCall still={false} paused={false} />);
    advance(T.betweenTurns);
    expect(shown(container)).toBe(2);
  });

  it("tags each line with its language", () => {
    const { container } = render(<SampleCall still paused={false} />);
    expect(container.querySelectorAll('[lang="ny"]').length).toBe(SAMPLE_CALL.turns.length);
    expect(container.querySelectorAll('[lang="en"]').length).toBe(SAMPLE_CALL.turns.length);
  });
});

describe("Greeting line", () => {
  it("cycles the greetings with a fade", () => {
    const { container } = render(<GreetingLine still={false} paused={false} />);
    const p = () => container.querySelector(".t-greeting")!;
    expect(p().textContent).toContain(GREETINGS[0].text);
    advance(T.greetingEvery);
    expect(p().classList.contains("is-hidden")).toBe(true);
    advance(T.greetingFade);
    expect(p().textContent).toContain(GREETINGS[1].text);
    expect(p().textContent).toContain(GREETINGS[1].language);
    expect(p().querySelector(`[lang="${GREETINGS[1].lang}"]`)).not.toBeNull();
  });

  it("stays on one greeting for reduced motion or a hidden tab", () => {
    const { container } = render(<GreetingLine still paused={false} />);
    advance(20000);
    expect(container.textContent).toContain(GREETINGS[0].text);
    const hidden = render(<GreetingLine still={false} paused />);
    advance(20000);
    expect(hidden.container.textContent).toContain(GREETINGS[0].text);
  });
});

describe("Showcase panel", () => {
  it("is decorative and pauses when the tab is hidden", () => {
    const { container } = render(<SigninShowcase />);
    const panel = container.querySelector(".t-showcase")!;
    expect(panel).toHaveAttribute("aria-hidden", "true");
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(panel.classList.contains("is-paused")).toBe(true);
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    expect(panel.classList.contains("is-paused")).toBe(false);
  });

  it("keeps the native-review flag on the content", () => {
    expect(SAMPLE_CALL.needsNativeReview).toBe(true);
  });
});
