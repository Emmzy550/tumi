import { Headset, Inbox } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Transcript } from "../components/calls";
import { CloseCallButton, StaffReply, TakeOverButton } from "../components/TakeOver";
import { Button, Chip, EmptyState, Load, MockTag, PageHeader, StatusChip } from "../components/ui";
import { duration, langLabel, shortTime } from "../format";
import { useApi, useDocumentTitle, useNow } from "../hooks";
import { useLiveEvents } from "../live";
import type { CallDetailT, CallSummary } from "../types";

function HandoverCard({ call, now, onChange }: { call: CallSummary; now: number; onChange: () => void }) {
  const [open, setOpen] = useState(call.status === "with_staff");
  const detail = useApi<CallDetailT>(open ? `/calls/${call.id}` : null);
  useLiveEvents((e) => {
    if (open && ((e.type === "call.turn" && e.call_id === call.id) || (e.type === "call.updated" && e.call.id === call.id))) detail.reload();
  });
  const waiting = call.status === "waiting_for_staff";
  return (
    <article className="t-card" style={waiting ? { background: "var(--accent-subtle)", borderColor: "var(--accent)" } : undefined} aria-labelledby={`h-${call.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-s3">
        <div className="min-w-0 t-stack" style={{ gap: "var(--space-2)" }}>
          <div className="flex flex-wrap items-center gap-s2">
            <h2 className="heading mono" id={`h-${call.id}`} style={{ fontFamily: "var(--font-mono)", fontSize: 15 }}>{call.id}</h2>
            <StatusChip status={call.status} />
            {call.is_mock && <MockTag />}
            <span className="caption t-muted">{langLabel(call.language)} · handed over <span className="mono">{shortTime(call.handover_at)}</span> · waiting <span className="mono">{duration(call.handover_at ?? call.started_at, call.taken_over_at, now)}</span></span>
          </div>
          <p className="body m-0"><strong>Why: </strong>{call.handover_reason}</p>
          {call.handover_summary && <p className="body-sm m-0">{call.handover_summary}</p>}
          <div className="flex flex-wrap gap-s2">
            {call.account_no ? <Chip tone="outline">Account {call.account_no}</Chip> : <Chip tone="outline">Caller not verified</Chip>}
            {call.caller_ref && <Chip tone="outline">Caller {call.caller_ref}</Chip>}
            {call.taken_over_by_name && <Chip tone="primary" icon={Headset}>{call.taken_over_by_name}</Chip>}
          </div>
        </div>
        <div className="flex flex-wrap items-start gap-s2">
          <TakeOverButton call={call} onDone={() => { setOpen(true); onChange(); }} />
          <CloseCallButton call={call} onDone={onChange} />
          <Button variant="ghost" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? "Hide transcript" : "Show transcript"}</Button>
        </div>
      </div>
      {open && (
        <div className="mt-s5 t-stack" style={{ gap: "var(--space-4)" }}>
          {detail.data ? <Transcript turns={detail.data.turns} live maxHeight="44vh" /> : <p className="body-sm t-muted">Loading transcript…</p>}
          <StaffReply call={detail.data?.call ?? call} onSent={detail.reload} />
          <Link to={`/calls/${call.id}`} className="body-sm">Open full call record</Link>
        </div>
      )}
    </article>
  );
}

export default function Handovers() {
  useDocumentTitle("Handover queue");
  const state = useApi<{ items: CallSummary[] }>("/handovers");
  const now = useNow(1000);
  useLiveEvents((e) => { if (e.type === "call.updated" || e.type === "call.started" || e.type === "reconnected") state.reload(); });

  return (
    <>
      <PageHeader title="Handover queue" description="Calls Tumi passed to staff: when it was unsure, when the caller asked for a person, or after two misunderstandings. Oldest first." />
      <Load state={state} what="the handover queue">
        {(d) => {
          const waiting = d.items.filter((c) => c.status === "waiting_for_staff");
          const withStaff = d.items.filter((c) => c.status === "with_staff");
          if (d.items.length === 0) {
            return <EmptyState icon={Inbox} title="No one is waiting" body="When Tumi hands a call to staff, it appears here with a short summary of what the caller said and why." />;
          }
          return (
            <div className="t-stack" style={{ gap: "var(--space-6)" }}>
              <section aria-labelledby="waiting-h" className="t-stack" style={{ gap: "var(--space-4)" }}>
                <h2 className="heading flex items-center gap-s2" id="waiting-h">
                  Waiting for staff
                  {waiting.length > 0 ? <span className="t-count" aria-label={`${waiting.length} need attention`}>{waiting.length}</span> : <span className="mono t-muted">0</span>}
                </h2>
                {waiting.length === 0 ? <p className="body-sm t-muted">No one is waiting.</p> : waiting.map((c) => <HandoverCard key={c.id} call={c} now={now} onChange={state.reload} />)}
              </section>
              {withStaff.length > 0 && (
                <section aria-labelledby="staff-h" className="t-stack" style={{ gap: "var(--space-4)" }}>
                  <h2 className="heading" id="staff-h">With staff <span className="mono t-muted">{withStaff.length}</span></h2>
                  {withStaff.map((c) => <HandoverCard key={c.id} call={c} now={now} onChange={state.reload} />)}
                </section>
              )}
            </div>
          );
        }}
      </Load>
    </>
  );
}
