// The sign-in page's right-hand panel: a gently "speaking" waveform, a sample
// call that plays one bubble at a time, and a line of greetings. Calm by design:
// no motion under prefers-reduced-motion, and everything pauses while the tab is hidden.

import { Check } from "lucide-react";
import { useEffect, useState } from "react";
import { GREETINGS, SAMPLE_CALL, SHOWCASE_TIMING as T } from "../content/signinShowcase";

export function usePrefersReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(() => typeof window !== "undefined" && window.matchMedia?.(query).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return;
    const on = () => setReduced(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return reduced;
}

export function usePageVisible(): boolean {
  const [visible, setVisible] = useState(() => typeof document === "undefined" || document.visibilityState !== "hidden");
  useEffect(() => {
    const on = () => setVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, []);
  return visible;
}

// Eight pills, each with its own rhythm so the waveform reads as speech, not a metronome.
const PILLS = [
  { h: 40, d: 1.7, delay: -0.2 }, { h: 88, d: 1.3, delay: -0.9 }, { h: 136, d: 1.9, delay: -0.4 },
  { h: 72, d: 1.5, delay: -1.3 }, { h: 168, d: 2.1, delay: -0.7 }, { h: 104, d: 1.4, delay: -1.1 },
  { h: 56, d: 1.8, delay: -0.3 }, { h: 24, d: 1.6, delay: -0.8 },
];

function Illustration() {
  return (
    <svg className="t-showcase__svg" viewBox="0 0 520 380" preserveAspectRatio="xMidYMid meet" aria-hidden="true" focusable="false">
      <rect className="t-drift-b" x="66" y="190" width="68" height="150" rx="12" style={{ fill: "var(--primary-hover)" }} />
      <rect x="150" y="20" width="220" height="300" rx="12" style={{ fill: "var(--primary)" }} />
      <rect className="t-drift-a" x="386" y="20" width="110" height="130" rx="12" style={{ fill: "var(--accent)" }} />
      <rect className="t-drift-b" x="386" y="166" width="52" height="52" rx="6" style={{ fill: "var(--accent-hover)" }} />
      {PILLS.map((p, i) => (
        <rect key={i} className="t-speak" x={176 + i * 24} y={170 - p.h / 2} width="12" height={p.h} rx="6"
          style={{ fill: "var(--surface-sunken)", ["--d" as string]: `${p.d}s`, ["--delay" as string]: `${p.delay}s` }} />
      ))}
    </svg>
  );
}

/** Plays the sample conversation: one bubble about every 1.5 s, then the outcome chip, hold, fade, repeat. */
export function SampleCall({ still, paused }: { still: boolean; paused: boolean }) {
  const total = SAMPLE_CALL.turns.length + 1; // turns + outcome chip
  const [shown, setShown] = useState(still ? total : 0);
  const [fading, setFading] = useState(false);

  useEffect(() => {
    if (still) { setShown(total); setFading(false); }
  }, [still, total]);

  useEffect(() => {
    if (still || paused) return;
    let delay: number;
    let next: () => void;
    if (fading) {
      delay = T.fadeOut;
      next = () => { setShown(0); setFading(false); };
    } else if (shown < total) {
      delay = shown === 0 ? T.firstTurnDelay : T.betweenTurns;
      next = () => setShown((s) => s + 1);
    } else {
      delay = T.holdAtEnd;
      next = () => setFading(true);
    }
    const id = window.setTimeout(next, delay);
    return () => window.clearTimeout(id);
  }, [shown, fading, still, paused, total]);

  return (
    <div className="t-sample" data-shown={shown} data-fading={fading || undefined}>
      <div className="t-sample__head">
        <span className="t-chip t-chip--outline">{SAMPLE_CALL.label}</span>
        <span className="caption t-muted">{SAMPLE_CALL.note}</span>
      </div>
      <div className={`t-sample__body${fading ? " is-fading" : ""}`}>
        {SAMPLE_CALL.turns.map((turn, i) => (
          <div key={i} className={`t-sample__item t-turn--${turn.speaker}${i < shown ? " is-in" : ""}`}>
            <div className="t-bubble">
              <div className="t-bubble__source" lang={turn.lang}>{turn.text}</div>
              <div className="t-bubble__gloss" lang="en">{turn.english}</div>
            </div>
          </div>
        ))}
        <div className={`t-sample__item t-sample__outcome${shown >= total ? " is-in" : ""}`}>
          <span className="t-chip t-chip--success"><Check className="t-icon" aria-hidden />{SAMPLE_CALL.outcome}</span>
        </div>
      </div>
    </div>
  );
}

/** One greeting at a time, cross-fading every few seconds. */
export function GreetingLine({ still, paused }: { still: boolean; paused: boolean }) {
  const [index, setIndex] = useState(0);
  const [visible, setVisible] = useState(true);
  useEffect(() => {
    if (still || paused) { setVisible(true); return; }
    const id = window.setTimeout(() => {
      if (visible) setVisible(false);
      else { setIndex((i) => (i + 1) % GREETINGS.length); setVisible(true); }
    }, visible ? T.greetingEvery : T.greetingFade);
    return () => window.clearTimeout(id);
  }, [visible, still, paused]);
  const g = GREETINGS[still ? 0 : index];
  return (
    <p className={`t-greeting${visible ? "" : " is-hidden"}`} data-greeting={g.lang}>
      <span lang={g.lang}>{g.text}</span>
      <span className="t-greeting__lang">{g.language}</span>
    </p>
  );
}

export default function SigninShowcase() {
  const reduced = usePrefersReducedMotion();
  const visible = usePageVisible();
  const paused = !visible;
  return (
    // Decorative: hidden from screen readers so nothing is announced while it plays.
    <div className={`t-login-art t-showcase${paused ? " is-paused" : ""}${reduced ? " is-still" : ""}`} aria-hidden="true">
      <div className="t-showcase__stage">
        <div className="t-showcase__art"><Illustration /></div>
        <SampleCall still={reduced} paused={paused} />
      </div>
      <div className="t-showcase__text">
        <GreetingLine still={reduced} paused={paused} />
        <p className="display m-0">Every customer heard in their own language.</p>
        <p className="body t-muted mt-s3 mb-0">With proof of what the agent did.</p>
      </div>
    </div>
  );
}
