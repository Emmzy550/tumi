// Call-specific signature components: transcript bubbles, waveform,
// gateway timeline, step track and integration status.

import { Check, CircleSlash, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { time } from "../format";
import type { AuditT, Integration, TurnT } from "../types";
import { Chip, ConfidenceChip, DraftChip, StatusChip, cx } from "./ui";

const LANG_ATTR: Record<string, string> = { ny: "ny", en: "en", bem: "bem", toi: "toi", loz: "loz" };

export function TranscriptTurn({ turn }: { turn: TurnT }) {
  const who = turn.speaker === "agent" ? "Tumi" : turn.speaker === "staff" ? (turn.staff_name ?? "Staff") : "Caller";
  const side = turn.speaker === "caller" ? "caller" : turn.speaker === "staff" ? "staff" : "agent";
  return (
    <div className={`t-turn t-turn--${side}`}>
      <div className="t-turn__meta">
        {turn.speaker === "caller" && <ConfidenceChip value={turn.confidence} typed={turn.typed} />}
        <span className="t-turn__speaker">{who}</span>
        <time dateTime={turn.at}>{time(turn.at)}</time>
        {turn.speaker === "agent" && turn.review_status === "draft" && <DraftChip />}
        {turn.speaker === "agent" && turn.review_status === "reviewed" && <StatusChip status="reviewed" />}
      </div>
      <div className="t-bubble">
        <div className="t-bubble__source" lang={LANG_ATTR[turn.lang] ?? "ny"}>{turn.text}</div>
        {turn.gloss && turn.lang !== "en" && <div className="t-bubble__gloss" lang="en">{turn.gloss}</div>}
        {!turn.gloss && turn.lang !== "en" && turn.speaker !== "agent" && (
          <div className="t-bubble__note">No English translation: a translation service isn't connected.</div>
        )}
      </div>
    </div>
  );
}

/** The transcript log. Follows new turns unless the reader has scrolled up. */
export function Transcript({ turns, live, maxHeight }: { turns: TurnT[]; live?: boolean; maxHeight?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [pinned, setPinned] = useState(true);
  useEffect(() => {
    const el = ref.current;
    if (el && live && pinned) el.scrollTop = el.scrollHeight;
  }, [turns.length, live, pinned]);
  return (
    <div
      ref={ref}
      className="t-transcript overflow-y-auto pr-s1"
      style={{ maxHeight }}
      role="log"
      aria-live={live ? "polite" : "off"}
      aria-label="Call transcript"
      tabIndex={0}
      onScroll={(e) => {
        const el = e.currentTarget;
        setPinned(el.scrollHeight - el.scrollTop - el.clientHeight < 40);
      }}
    >
      {turns.map((t) => <TranscriptTurn key={t.id} turn={t} />)}
    </div>
  );
}

export function Waveform({ state }: { state: "agent" | "caller" | "idle" }) {
  const label = state === "agent" ? "Tumi speaking" : state === "caller" ? "Caller speaking" : "Silence";
  return (
    <span className="inline-flex items-center gap-s2">
      <span className={cx("t-wave", state === "caller" && "t-wave--caller", state === "idle" && "t-wave--idle")} role="img" aria-label={label}>
        <span /><span /><span /><span /><span />
      </span>
      <span className={cx("body-sm", state === "idle" && "t-muted")}>{label}</span>
    </span>
  );
}

const OP_LABEL: Record<string, string> = {
  verify_caller: "Verify caller",
  get_account_summary: "Read account",
  find_pending_payment: "Find pending payment",
  open_payment_check: "Open payment check",
  check_promise_terms: "Check promise against rules",
  record_promise: "Record promise",
  issue_unlock_code: "Issue unlock code",
  log_fault: "Log fault",
  request_handover: "Hand to staff",
};

export function GatewayTimeline({ items }: { items: AuditT[] }) {
  return (
    <ol className="t-timeline" aria-label="Gateway decisions">
      {items.map((e) => {
        const allowed = e.allowed !== false;
        return (
          <li key={e.id} className={`t-timeline__item t-timeline__item--${allowed ? "allowed" : "denied"}`}>
            <span className="t-timeline__mark">
              {allowed ? <Check className="t-icon" aria-hidden /> : <X className="t-icon" aria-hidden />}
            </span>
            <div className="min-w-0">
              <div className="t-timeline__head">
                <span className="t-timeline__op" title={OP_LABEL[e.op]}>{e.op}</span>
                <StatusChip status={allowed ? "allowed" : "denied"} />
                <time dateTime={e.at}>{time(e.at)}</time>
              </div>
              <div className="t-timeline__reason">{e.summary}</div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function StepTrack({ steps, current, order }: { steps: Record<string, string>; current: string; order: string[] }) {
  const idx = order.indexOf(current);
  return (
    <ol className="t-steps" aria-label="Call flow">
      {order.map((s, i) => (
        <li key={s} className={cx("t-step", i < idx && "t-step--done")} aria-current={s === current ? "step" : undefined}>
          {steps[s] ?? s}
        </li>
      ))}
    </ol>
  );
}

export function IntegrationCard({ item }: { item: Integration }) {
  const chip =
    item.status === "connected" ? <StatusChip status="connected" />
    : item.status === "mock" ? <Chip tone="warning">Mock</Chip>
    : item.status === "error" ? <StatusChip status="error" label="Check failed" />
    : <Chip tone="danger" icon={CircleSlash}>Not connected</Chip>;
  return (
    <div className="t-card t-integration">
      <div className="min-w-0">
        <div className="t-integration__name">{item.name}</div>
        <div className="body-sm t-muted">{item.purpose}</div>
        {item.detail && <div className="body-sm mt-s2">{item.detail}</div>}
        {item.message && <div className="body-sm mt-s2" style={{ color: "var(--danger)" }}>{item.message}</div>}
        {item.status !== "connected" && item.steps && item.steps.length > 0 && (
          <ol>{item.steps.map((s, i) => <li key={i}><StepText text={s} /></li>)}</ol>
        )}
        <div className="caption t-muted mt-s2">Last check <span className="mono">{time(item.checked_at)}</span></div>
      </div>
      {chip}
    </div>
  );
}

/** Render ENV_VAR names and paths in setup steps as code. */
function StepText({ text }: { text: string }) {
  const parts = text.split(/(\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b(?:=\w+)?|https?:\/\/\S+?(?=[\s.]*$|\s)|pip install -r [\w.-]+\.txt|tumi\/crm\.py)/g);
  return <>{parts.map((p, i) => (i % 2 === 1 ? <code key={i}>{p}</code> : <span key={i}>{p}</span>))}</>;
}
