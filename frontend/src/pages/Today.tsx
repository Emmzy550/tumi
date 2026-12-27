import { FlaskConical, Headset, PhoneCall } from "lucide-react";
import { useRef } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Card, EmptyState, Load, MockTag, PageHeader, Skeleton, StatTile, StatusChip } from "../components/ui";
import { calendarDay, langLabel, percent, shortTime } from "../format";
import { useApi, useCan, useDocumentTitle } from "../hooks";
import { useLiveEvents } from "../live";
import type { TodayT } from "../types";

function TodaySkeleton() {
  return (
    <div className="t-stack" style={{ gap: "var(--space-5)" }} aria-busy="true" aria-label="Loading">
      <div className="grid gap-s4 grid-cols-2 lg:grid-cols-5">
        {Array.from({ length: 5 }, (_, i) => <div key={i} className="t-card t-stack"><Skeleton w="60%" /><Skeleton h={30} w="40%" /><Skeleton w="50%" /></div>)}
      </div>
      <div className="t-card"><Skeleton h={120} /></div>
    </div>
  );
}

export default function Today() {
  useDocumentTitle("Today");
  const state = useApi<TodayT>("/today");
  const canSim = useCan("simulator.use");
  const navigate = useNavigate();
  const timer = useRef<number>();
  useLiveEvents((e) => {
    if (e.type.startsWith("call.") || e.type.endsWith(".created") || e.type === "reconnected") {
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(state.reload, 400);
    }
  });

  return (
    <>
      <PageHeader title="Today" description={state.data ? `${calendarDay(state.data.date)}, Lusaka time. Every figure comes from stored calls.` : undefined}
        meta={state.data?.includes_mock ? <MockTag /> : undefined} />
      <Load state={state} what="today's figures" skeleton={<TodaySkeleton />}>
        {(t) => {
          const none = t.total_calls_ever === 0;
          const v = (n: number) => (none ? null : n);
          const share = percent(t.resolved_without_staff, t.calls_ended);
          const mockNote = t.includes_mock ? " · Mock data" : "";
          const maxHour = Math.max(1, ...t.by_hour.map((h) => h.calls));
          const maxLang = Math.max(1, ...t.by_language.map((l) => l.calls));
          return (
            <div className="t-stack" style={{ gap: "var(--space-5)" }}>
              <div className="grid gap-s4 grid-cols-2 lg:grid-cols-5">
                <StatTile label="Calls handled" value={v(t.calls_handled)} meta={`Since 00:00${mockNote}`} />
                <StatTile label="Resolved without staff" value={none ? null : share === null ? "—" : `${share}%`}
                  meta={t.calls_ended ? `${t.resolved_without_staff} of ${t.calls_ended} finished calls` : "No finished calls today"} />
                <StatTile label="Handovers" value={v(t.handovers)} meta={t.waiting_now ? `${t.waiting_now} waiting now` : "None waiting now"} />
                <StatTile label="Promises recorded" value={v(t.promises_recorded)} meta={`Read back and confirmed${mockNote}`} />
                <StatTile label="Tickets opened" value={v(t.tickets_opened)} meta="Faults and payment checks" />
              </div>

              {none ? (
                <EmptyState icon={PhoneCall} title="No calls yet"
                  body="Calls appear here as soon as Tumi answers one. Try the text simulator to make a test call."
                  action={canSim ? <Link to="/simulator" className="t-btn t-btn--secondary t-btn--sm"><FlaskConical className="t-icon" aria-hidden />Open simulator</Link> : undefined} />
              ) : (
                <div className="grid gap-s5 lg:grid-cols-[1.4fr_1fr]">
                  <Card title="Calls by hour" id="hours">
                    {t.calls_handled === 0 ? (
                      <p className="body-sm t-muted">No calls yet today.</p>
                    ) : (
                      <figure className="m-0">
                        <div className="t-hours" role="img" aria-label={`Calls per hour today: ${t.by_hour.filter((h) => h.calls).map((h) => `${h.hour}:00 ${h.calls}`).join(", ")}`}>
                          {t.by_hour.map((h) => (
                            <div key={h.hour} className={h.calls ? "" : "zero"} style={{ height: `${(h.calls / maxHour) * 100}%` }} title={`${String(h.hour).padStart(2, "0")}:00 · ${h.calls} calls`} />
                          ))}
                        </div>
                        <figcaption className="flex justify-between caption t-muted mt-s2 mono"><span>00</span><span>06</span><span>12</span><span>18</span><span>23</span></figcaption>
                      </figure>
                    )}
                  </Card>
                  <Card title="Calls by language" id="langs">
                    {t.by_language.length === 0 ? (
                      <p className="body-sm t-muted">No calls yet today.</p>
                    ) : (
                      <div className="t-bars">
                        {t.by_language.map((l) => (
                          <div key={l.language} className="t-bar-row">
                            <span>{l.label}</span>
                            <div className="t-bar-track" aria-hidden><div className="t-bar-fill" style={{ width: `${(l.calls / maxLang) * 100}%` }} /></div>
                            <span className="mono text-right">{l.calls}</span>
                          </div>
                        ))}
                        <p className="caption t-muted">Language is detected from what callers say. Nyanja is assumed until another language is heard.</p>
                      </div>
                    )}
                  </Card>
                </div>
              )}

              {!none && (
                <div className="grid gap-s5 lg:grid-cols-[1fr_1.4fr] items-start">
                  <Card title="Right now" id="now">
                    <dl className="t-dl">
                      <dt>Calls in progress</dt><dd className="mono">{t.active_now}</dd>
                      <dt>Waiting for staff</dt>
                      <dd>{t.waiting_now ? <Link to="/handovers" className="inline-flex items-center gap-s1"><Headset className="t-icon" aria-hidden />{t.waiting_now} in the handover queue</Link> : <span className="mono">0</span>}</dd>
                    </dl>
                  </Card>
                  <Card title="Latest calls" id="recent" pad={false} actions={<Link to="/calls" className="body-sm">All calls</Link>}>
                    <div className="t-table-wrap" style={{ border: 0, borderTop: "1px solid var(--border)", borderRadius: "0 0 var(--radius-card) var(--radius-card)" }}>
                      <table className="t-table">
                        <thead><tr><th scope="col">Call</th><th scope="col">Started</th><th scope="col">Language</th><th scope="col">Status</th></tr></thead>
                        <tbody>
                          {t.recent.map((c) => (
                            <tr key={c.id} className="t-row-link" onClick={() => navigate(`/calls/${c.id}`)}>
                              <td className="t-id"><Link to={`/calls/${c.id}`}>{c.id}</Link></td>
                              <td className="t-id">{shortTime(c.started_at)}</td>
                              <td>{langLabel(c.language)}</td>
                              <td><StatusChip status={c.status === "ended" ? (c.outcome ?? "ended") : c.status} /></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </Card>
                </div>
              )}
            </div>
          );
        }}
      </Load>
    </>
  );
}
