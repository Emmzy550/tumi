import { CheckCircle2, Headset, Send } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { useAction, useCan, useMe } from "../hooks";
import type { CallSummary } from "../types";
import { Banner, Button, FormError } from "./ui";

/** Copper "Take over": a person is needed. Server enforces the role. */
export function TakeOverButton({ call, onDone, size = "md" }: { call: CallSummary; onDone?: () => void; size?: "md" | "sm" }) {
  const needed = call.status === "active" ? "calls.take_over_live" : "handover.handle";
  const allowed = useCan(needed);
  const action = useAction();
  if (call.status !== "active" && call.status !== "waiting_for_staff") return null;
  const roles = call.status === "active" ? "Supervisors and Admins" : "Agents, Supervisors and Admins";
  return (
    <span className="inline-flex flex-col items-start gap-s1">
      <Button variant="accent" size={size} icon={Headset} disabled={!allowed || action.pending}
        title={allowed ? undefined : `${roles} can take over this call.`}
        onClick={async () => { if (await action.run(() => api.post(`/calls/${call.id}/takeover`))) onDone?.(); }}>
        {action.pending ? "Taking over…" : "Take over"}
      </Button>
      {!allowed && <span className="caption t-muted">{roles} can take over.</span>}
      {action.error && <span className="caption" role="alert" style={{ color: "var(--danger)" }}>{action.error}</span>}
    </span>
  );
}

/** Reply box for the staff member who took over a simulator call. */
export function StaffReply({ call, onSent }: { call: CallSummary; onSent?: () => void }) {
  const me = useMe();
  const [text, setText] = useState("");
  const action = useAction();
  if (call.status !== "with_staff") return null;
  if (call.taken_over_by !== me.user.id) {
    return <Banner tone="info" icon={Headset}>{call.taken_over_by_name ?? "A colleague"} is handling this call.</Banner>;
  }
  if (call.channel === "phone") {
    return <Banner tone="info" icon={Headset}>The call was transferred to the staff phone. Speak to the caller there, then close the call here.</Banner>;
  }
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    if (await action.run(() => api.post(`/calls/${call.id}/staff-turns`, { text: text.trim() }))) {
      setText("");
      onSent?.();
    }
  };
  return (
    <form onSubmit={submit} className="t-stack">
      <FormError message={action.error} />
      <div className="flex gap-s2">
        <label htmlFor={`reply-${call.id}`} className="t-sr">Your reply to the caller</label>
        <input id={`reply-${call.id}`} className="t-input" placeholder="You're on the call. Type your reply to the caller." value={text}
          onChange={(e) => setText(e.target.value)} autoComplete="off" />
        <Button type="submit" variant="primary" icon={Send} disabled={action.pending || !text.trim()}>Send</Button>
      </div>
    </form>
  );
}

export function CloseCallButton({ call, onDone }: { call: CallSummary; onDone?: () => void }) {
  const me = useMe();
  const allowed = useCan("handover.handle");
  const action = useAction();
  const mine = call.taken_over_by === me.user.id || ["admin", "supervisor"].includes(me.user.role);
  if (!allowed || call.status === "active" || call.status === "ended") return null;
  if (call.status === "with_staff" && !mine) return null;
  return (
    <span className="inline-flex flex-col items-start gap-s1">
      <Button icon={CheckCircle2} disabled={action.pending}
        onClick={async () => { if (await action.run(() => api.post(`/calls/${call.id}/end`))) onDone?.(); }}>
        {action.pending ? "Closing…" : "Close call"}
      </Button>
      {action.error && <span className="caption" role="alert" style={{ color: "var(--danger)" }}>{action.error}</span>}
    </span>
  );
}
