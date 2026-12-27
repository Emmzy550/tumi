import { FlaskConical, ListOrdered, SearchX } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, qs } from "../api";
import { Button, EmptyState, Field, Load, MockTag, PageHeader, StatusChip } from "../components/ui";
import { dateTime, duration, LANG_LABEL, langLabel, OUTCOME_LABEL } from "../format";
import { useApi, useCan, useDocumentTitle } from "../hooks";
import { useLiveEvents } from "../live";
import type { CallSummary } from "../types";

interface ListT { items: CallSummary[]; total: number; steps: Record<string, string> }

export default function CallHistory() {
  useDocumentTitle("Call history");
  const navigate = useNavigate();
  const canSim = useCan("simulator.use");
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [outcome, setOutcome] = useState("");
  const [language, setLanguage] = useState("");
  const [channel, setChannel] = useState("");
  const [extra, setExtra] = useState<CallSummary[]>([]);
  const [loadingMore, setLoadingMore] = useState(false);

  useEffect(() => { const t = window.setTimeout(() => setDebounced(q.trim()), 250); return () => window.clearTimeout(t); }, [q]);
  const filters = { q: debounced, outcome, language, channel };
  const path = `/calls${qs({ ...filters, limit: 50 })}`;
  const state = useApi<ListT>(path);
  useEffect(() => setExtra([]), [path]);
  useLiveEvents((e) => { if (e.type === "call.updated" || e.type === "call.started" || e.type === "reconnected") state.reload(); });

  const filtered = Boolean(debounced || outcome || language || channel);
  const clear = () => { setQ(""); setOutcome(""); setLanguage(""); setChannel(""); };

  const loadMore = async () => {
    if (!state.data) return;
    setLoadingMore(true);
    try {
      const more = await api.get<ListT>(`/calls${qs({ ...filters, limit: 50, offset: state.data.items.length + extra.length })}`);
      setExtra((x) => [...x, ...more.items]);
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <>
      <PageHeader title="Call history" description="Every call Tumi answered, with what was said and every gateway decision." />
      <div className="t-card mb-s5" style={{ padding: "var(--space-4)" }}>
        <div className="grid gap-s3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr_auto] items-end">
          <Field label="Search">
            <input className="t-input" placeholder="Call ID, account number or handover note" value={q} onChange={(e) => setQ(e.target.value)} type="search" />
          </Field>
          <Field label="Outcome">
            <select className="t-input" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
              <option value="">Any outcome</option>
              {Object.entries(OUTCOME_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Field>
          <Field label="Language">
            <select className="t-input" value={language} onChange={(e) => setLanguage(e.target.value)}>
              <option value="">Any language</option>
              {Object.entries(LANG_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Field>
          <Field label="Channel">
            <select className="t-input" value={channel} onChange={(e) => setChannel(e.target.value)}>
              <option value="">Phone and simulator</option>
              <option value="phone">Phone</option>
              <option value="simulator">Simulator</option>
            </select>
          </Field>
          <Button onClick={clear} disabled={!filtered} variant="ghost">Clear filters</Button>
        </div>
      </div>
      <Load state={state} what="call history">
        {(d) => {
          const rows = [...d.items, ...extra];
          if (d.total === 0 && !filtered) {
            return <EmptyState icon={ListOrdered} title="No calls yet" body="Calls appear here as soon as Tumi answers one. Try the text simulator to make a test call."
              action={canSim ? <Link to="/simulator" className="t-btn t-btn--secondary t-btn--sm"><FlaskConical className="t-icon" aria-hidden />Open simulator</Link> : undefined} />;
          }
          if (d.total === 0) {
            return <EmptyState icon={SearchX} title="No calls match" body="Try a different search or clear the filters." action={<Button size="sm" onClick={clear}>Clear filters</Button>} />;
          }
          return (
            <>
              <p className="caption t-muted mb-s2" aria-live="polite">{d.total} {d.total === 1 ? "call" : "calls"}{filtered ? " match" : ""}</p>
              <div className="t-table-wrap t-table-scroll">
                <table className="t-table">
                  <thead>
                    <tr>
                      <th scope="col">Call</th><th scope="col">Started</th><th scope="col">Length</th><th scope="col">Language</th>
                      <th scope="col">Channel</th><th scope="col">Account</th><th scope="col">Outcome</th><th scope="col" className="t-num">Turns</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((c) => (
                      <tr key={c.id} className="t-row-link" onClick={() => navigate(`/calls/${c.id}`)}>
                        <td className="t-id"><Link to={`/calls/${c.id}`} onClick={(e) => e.stopPropagation()}>{c.id}</Link></td>
                        <td className="t-id whitespace-nowrap">{dateTime(c.started_at)}</td>
                        <td className="t-id">{c.ended_at ? duration(c.started_at, c.ended_at) : "—"}</td>
                        <td>{langLabel(c.language)}</td>
                        <td>{c.channel === "simulator" ? <span className="inline-flex gap-s2 items-center">Simulator{c.is_mock && <MockTag />}</span> : "Phone"}</td>
                        <td className="t-id">{c.account_no ?? <span className="t-muted">Not verified</span>}</td>
                        <td><StatusChip status={c.status === "ended" ? (c.outcome ?? "ended") : c.status} /></td>
                        <td className="t-num">{c.turn_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {rows.length < d.total && (
                <div className="mt-s4 flex justify-center">
                  <Button onClick={loadMore} disabled={loadingMore}>{loadingMore ? "Loading…" : `Show more (${d.total - rows.length} left)`}</Button>
                </div>
              )}
            </>
          );
        }}
      </Load>
    </>
  );
}
