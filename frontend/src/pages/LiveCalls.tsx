import { FlaskConical, PhoneCall } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { GatewayTimeline, StepTrack, Transcript, Waveform } from "../components/calls";
import { CloseCallButton, StaffReply, TakeOverButton } from "../components/TakeOver";
import { Banner, Card, Chip, EmptyState, ErrorState, Load, MockTag, PageHeader, Skeleton, StatusChip, cx } from "../components/ui";
import { duration, langLabel, STATUS_LABEL } from "../format";
import { useApi, useCan, useDocumentTitle, useNow } from "../hooks";
import { useLiveEvents } from "../live";
import type { CallDetailT, CallSummary } from "../types";

const FLOW = ["greeting", "verify", "menu"];

function speaking(detail: CallDetailT | null, now: number): "agent" | "caller" | "idle" {
  const last = detail?.turns[detail.turns.length - 1];
  if (!last || detail?.call.status === "ended") return "idle";
  if (now - new Date(last.at).getTime() > 6000) return "idle";
  return last.speaker === "caller" ? "caller" : "agent";
}

export default function LiveCalls() {
  useDocumentTitle("Live calls");
  const { id } = useParams();
  const navigate = useNavigate();
  const list = useApi<{ items: CallSummary[]; steps: Record<string, string> }>("/calls?status=live&limit=100");
  const detail = useApi<CallDetailT>(id ? `/calls/${id}` : null);
  const canSim = useCan("simulator.use");
  const now = useNow(1000);
  const refetch = useRef<number>();

  useEffect(() => {
    if (!id && list.data?.items.length) navigate(`/live/${list.data.items[0].id}`, { replace: true });
  }, [id, list.data, navigate]);

  useLiveEvents((e) => {
    if (e.type === "reconnected") { list.reload(); detail.reload(); return; }
    if (e.type === "call.started") {
      list.setData((d) => d && !d.items.some((c) => c.id === e.call.id) ? { ...d, items: [e.call, ...d.items] } : d);
    } else if (e.type === "call.updated") {
      list.setData((d) => {
        if (!d) return d;
        const exists = d.items.some((c) => c.id === e.call.id);
        const items = exists ? d.items.map((c) => (c.id === e.call.id ? { ...c, ...e.call } : c)) : [e.call, ...d.items];
        return { ...d, items: items.filter((c) => c.status !== "ended" || c.id === id) };
      });
      if (e.call.id === id) detail.setData((d) => (d ? { ...d, call: { ...d.call, ...e.call } } : d));
    } else if (e.type === "call.turn" && e.call_id === id) {
      detail.setData((d) => (d && !d.turns.some((t) => t.id === e.turn.id) ? { ...d, turns: [...d.turns, e.turn] } : d));
    } else if (e.type === "call.gateway" && e.call_id === id) {
      detail.setData((d) => (d && !d.gateway.some((g) => g.id === e.decision.id) ? { ...d, gateway: [...d.gateway, e.decision] } : d));
    } else if ((e.type === "promise.created" || e.type === "ticket.created") && id) {
      window.clearTimeout(refetch.current);
      refetch.current = window.setTimeout(detail.reload, 300);
    }
  });

  const live = list.data?.items.filter((c) => c.status !== "ended") ?? [];
  const sel = detail.data;

  return (
    <>
      <PageHeader title="Live calls" description="Calls Tumi is handling now. Transcripts update as people speak." />
      <Load state={list} what="live calls">
        {() => live.length === 0 && !id ? (
          <EmptyState icon={PhoneCall} title="No calls in progress"
            body="Calls appear here the moment Tumi answers. Start a test call in the simulator to watch one live."
            action={canSim ? <Link to="/simulator" className="t-btn t-btn--secondary t-btn--sm"><FlaskConical className="t-icon" aria-hidden />Open simulator</Link> : undefined} />
        ) : (
          <div className="grid gap-s5 lg:grid-cols-[320px_minmax(0,1fr)]">
            <nav aria-label="Calls in progress" className="t-stack">
              {live.length === 0 && <p className="body-sm t-muted">No other calls in progress.</p>}
              {live.map((c) => (
                <Link key={c.id} to={`/live/${c.id}`} aria-current={c.id === id ? "true" : undefined}
                  className={cx("t-card block no-underline", c.status === "waiting_for_staff" && "border-[var(--accent)]")}
                  style={{ padding: "var(--space-4)", color: "var(--ink)", background: c.id === id ? "var(--primary-subtle)" : undefined, borderColor: c.id === id ? "var(--primary)" : undefined }}>
                  <div className="flex items-center justify-between gap-s2">
                    <span className="mono">{c.id}</span>
                    <span className="mono caption t-muted">{duration(c.started_at, null, now)}</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-s2 mt-s2">
                    <StatusChip status={c.status} />
                    <span className="caption t-muted">{langLabel(c.language)} · {list.data?.steps[c.step] ?? c.step}</span>
                  </div>
                  {c.is_mock && <div className="mt-s2"><MockTag /></div>}
                </Link>
              ))}
            </nav>

            <div className="min-w-0">
              {!id ? null : detail.error && !sel ? <ErrorState error={detail.error} what="the call" onRetry={detail.reload} />
                : !sel ? <div className="t-card t-stack"><Skeleton h={28} w="40%" /><Skeleton h={160} /></div>
                : (
                <div className="grid gap-s5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
                  <Card id="live" title={<span className="inline-flex items-center gap-s3 flex-wrap"><span className="mono">{sel.call.id}</span><StatusChip status={sel.call.status === "ended" ? (sel.call.outcome ?? "ended") : sel.call.status} /></span>}
                    actions={<><TakeOverButton call={sel.call} onDone={detail.reload} /><CloseCallButton call={sel.call} onDone={detail.reload} /></>}>
                    <div className="t-stack" style={{ gap: "var(--space-4)" }}>
                      <div className="flex flex-wrap items-center gap-s3">
                        <Waveform state={speaking(sel, now)} />
                        <span className="caption t-muted">{langLabel(sel.call.language)} · {sel.call.channel === "simulator" ? "Simulator" : "Phone"} · <span className="mono">{duration(sel.call.started_at, sel.call.ended_at, now)}</span></span>
                        {sel.call.caller_ref && <Chip tone="outline">Caller {sel.call.caller_ref}</Chip>}
                        {sel.call.account_no && <Chip tone="outline">Account {sel.call.account_no}</Chip>}
                      </div>
                      {sel.call.status === "ended" && <Banner tone="info">This call has ended: {sel.call.end_reason}. <Link to={`/calls/${sel.call.id}`}>See the full record</Link>.</Banner>}
                      {sel.call.status === "waiting_for_staff" && <Banner tone="warning">Waiting for staff: {sel.call.handover_reason}</Banner>}
                      <Transcript turns={sel.turns} live maxHeight="56vh" />
                      <StaffReply call={sel.call} onSent={() => {}} />
                    </div>
                  </Card>
                  <div className="t-stack" style={{ gap: "var(--space-5)" }}>
                    <Card title="Step" id="step">
                      <p className="body-sm mb-s3"><strong>{sel.steps[sel.call.step] ?? sel.call.step}</strong> · {STATUS_LABEL[sel.call.status]}</p>
                      <StepTrack steps={sel.steps} current={sel.call.step} order={FLOW.includes(sel.call.step) ? FLOW : [...FLOW, sel.call.step]} />
                    </Card>
                    <Card title="Gateway decisions" id="gw">
                      {sel.gateway.length ? <GatewayTimeline items={sel.gateway} /> : <p className="body-sm t-muted">No requests for customer data yet.</p>}
                    </Card>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </Load>
    </>
  );
}
