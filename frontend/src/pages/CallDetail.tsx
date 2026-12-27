import { ArrowLeft, Clock, Ticket } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { GatewayTimeline, Transcript } from "../components/calls";
import { CloseCallButton, StaffReply, TakeOverButton } from "../components/TakeOver";
import { Banner, Card, Load, MockTag, PageHeader, Skeleton, StatusChip } from "../components/ui";
import { calendarDay, dateTime, duration, kwacha, langLabel, STATUS_LABEL, time } from "../format";
import { useApi, useDocumentTitle } from "../hooks";
import { useLiveEvents } from "../live";
import type { CallDetailT } from "../types";

function DetailSkeleton() {
  return (
    <div className="grid gap-s5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]" aria-busy="true" aria-label="Loading">
      <div className="t-card t-stack"><Skeleton h={22} w="30%" /><Skeleton h={60} /><Skeleton h={60} w="70%" /><Skeleton h={60} /></div>
      <div className="t-card t-stack"><Skeleton h={22} w="50%" /><Skeleton h={120} /></div>
    </div>
  );
}

export default function CallDetail() {
  const { id = "" } = useParams();
  useDocumentTitle(id);
  const state = useApi<CallDetailT>(`/calls/${id}`);
  useLiveEvents((e) => {
    if ((e.type === "call.updated" && e.call.id === id) || (e.type === "call.turn" && e.call_id === id) || e.type === "reconnected") state.reload();
  });

  return (
    <>
      <Link to="/calls" className="inline-flex items-center gap-s1 body-sm mb-s3"><ArrowLeft className="t-icon" aria-hidden />Call history</Link>
      <Load state={state} what="this call" skeleton={<DetailSkeleton />}>
        {(d) => {
          const c = d.call;
          return (
            <>
              <PageHeader title={c.id}
                description={`${c.channel === "simulator" ? "Simulator call" : "Phone call"} · ${langLabel(c.language)} · started ${dateTime(c.started_at)}`}
                meta={<><StatusChip status={c.status === "ended" ? (c.outcome ?? "ended") : c.status} />{c.is_mock && <MockTag />}</>}
                actions={<><TakeOverButton call={c} onDone={state.reload} /><CloseCallButton call={c} onDone={state.reload} />{c.status !== "ended" && <Link className="t-btn t-btn--secondary" to={`/live/${c.id}`}>Watch live</Link>}</>} />
              <div className="grid gap-s5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
                <div className="t-stack" style={{ gap: "var(--space-5)" }}>
                  <Card title="Recording" id="audio">
                    {d.recording ? (
                      <div className="t-stack">
                        <audio controls preload="none" src={`/api/calls/${c.id}/audio`} className="w-full">
                          Your browser can't play this recording.
                        </audio>
                        <p className="caption t-muted">
                          {Math.round((d.recording.duration_ms ?? 0) / 1000)} seconds · callers heard the recording notice ·
                          deleted automatically on {calendarDay(d.recording.delete_after.slice(0, 10))}
                        </p>
                      </div>
                    ) : (
                      <p className="body-sm t-muted">
                        {c.channel === "simulator"
                          ? "No audio: simulator calls are typed."
                          : "No recording is stored for this call. It may have passed the retention period and been deleted."}
                      </p>
                    )}
                  </Card>
                  <Card title="Transcript and translation" id="transcript">
                    {d.turns.length ? <Transcript turns={d.turns} live={c.status !== "ended"} /> : <p className="body-sm t-muted">Nothing was said on this call.</p>}
                    <div className="mt-s4"><StaffReply call={c} onSent={state.reload} /></div>
                    <p className="caption t-muted mt-s4">Tumi's Nyanja lines marked Draft have not yet been reviewed by a native speaker. Unlock codes are never stored; they appear as ••••.</p>
                  </Card>
                </div>
                <div className="t-stack" style={{ gap: "var(--space-5)" }}>
                  <Card title="Outcome" id="outcome">
                    <dl className="t-dl">
                      <dt>Status</dt><dd>{STATUS_LABEL[c.status]}</dd>
                      <dt>Outcome</dt><dd>{c.outcome ? <StatusChip status={c.outcome} /> : "In progress"}</dd>
                      {c.end_reason && <><dt>Ended</dt><dd>{c.end_reason} · <span className="mono">{time(c.ended_at)}</span></dd></>}
                      <dt>Length</dt><dd className="mono">{duration(c.started_at, c.ended_at)}</dd>
                      <dt>Caller</dt><dd className="mono">{c.caller_ref ?? "Unknown"}</dd>
                      <dt>Account</dt><dd className="mono">{c.account_no ?? "Not verified"}</dd>
                      {c.handover_reason && <><dt>Handover</dt><dd>{c.handover_reason}</dd></>}
                      {c.taken_over_by_name && <><dt>Taken over by</dt><dd>{c.taken_over_by_name} · <span className="mono">{time(c.taken_over_at)}</span></dd></>}
                    </dl>
                    {c.handover_summary && <div className="mt-s4"><Banner tone="warning">{c.handover_summary}</Banner></div>}
                  </Card>
                  <Card title="Gateway decisions" id="gateway">
                    {d.gateway.length ? <GatewayTimeline items={d.gateway} />
                      : <p className="body-sm t-muted">Tumi made no requests for customer data on this call.</p>}
                  </Card>
                  <Card title="Promises and tickets" id="linked">
                    {d.promises.length === 0 && d.tickets.length === 0 ? (
                      <p className="body-sm t-muted">No promises or tickets came from this call.</p>
                    ) : (
                      <ul className="t-stack m-0 p-0 list-none">
                        {d.promises.map((p) => (
                          <li key={p.id} className="flex flex-wrap items-center gap-s2">
                            <Clock className="t-icon" aria-hidden />
                            <Link to={`/promises?focus=${p.id}`} className="mono">{p.id}</Link>
                            <span className="body-sm">{kwacha(p.amount)} by {calendarDay(p.due_date)}</span>
                            <StatusChip status={p.status} />
                          </li>
                        ))}
                        {d.tickets.map((t) => (
                          <li key={t.id} className="flex flex-wrap items-center gap-s2">
                            <Ticket className="t-icon" aria-hidden />
                            <Link to={`/tickets?focus=${t.id}`} className="mono">{t.id}</Link>
                            <span className="body-sm">{t.kind === "fault" ? "Fault" : "Payment check"}</span>
                            <StatusChip status={t.status} />
                          </li>
                        ))}
                      </ul>
                    )}
                  </Card>
                  {d.events.length > 0 && (
                    <Card title="Call events" id="events">
                      <ul className="t-stack m-0 p-0 list-none">
                        {d.events.map((e) => (
                          <li key={e.id} className="body-sm"><span className="mono t-muted mr-s2">{time(e.at)}</span>{e.summary}</li>
                        ))}
                      </ul>
                    </Card>
                  )}
                </div>
              </div>
            </>
          );
        }}
      </Load>
    </>
  );
}
