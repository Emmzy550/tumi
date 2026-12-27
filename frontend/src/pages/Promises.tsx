import { Clock, RefreshCw, SearchX } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, qs } from "../api";
import { Banner, Button, EmptyState, Field, Load, MockTag, PageHeader, Segmented, StatusChip } from "../components/ui";
import { calendarDay, dateTime, kwacha } from "../format";
import { useAction, useApi, useCan, useDocumentTitle } from "../hooks";
import { useLiveEvents } from "../live";
import type { PromiseT } from "../types";

type Filter = "" | "upcoming" | "kept" | "missed";
interface ListT { items: PromiseT[]; counts: Record<"upcoming" | "kept" | "missed", number>; last_sync: string | null }

function Evidence({ p }: { p: PromiseT }) {
  if (!p.status_evidence) return <span className="t-muted">Awaiting payment records</span>;
  const e = p.status_evidence;
  return (
    <span className="body-sm">
      {kwacha(e.paid_total)} paid{e.payments.length ? ` (${e.payments.map((x) => x.ref).join(", ")})` : ""} · records through {calendarDay(e.statement_through)}
    </span>
  );
}

export default function Promises() {
  useDocumentTitle("Promises");
  const [params] = useSearchParams();
  const focus = params.get("focus");
  const [status, setStatus] = useState<Filter>("");
  const [q, setQ] = useState(focus ?? "");
  const [debounced, setDebounced] = useState(q);
  useEffect(() => { const t = window.setTimeout(() => setDebounced(q.trim()), 250); return () => window.clearTimeout(t); }, [q]);
  const state = useApi<ListT>(`/promises${qs({ status, q: debounced })}`);
  const canSync = useCan("promises.reconcile");
  const sync = useAction();
  const [result, setResult] = useState<string | null>(null);
  useLiveEvents((e) => { if (e.type === "promise.created" || e.type === "promises.changed" || e.type === "reconnected") state.reload(); });

  const runSync = async () => {
    setResult(null);
    const r = await sync.run(() => api.post<{ kept: number; missed: number; unchanged: number }>("/promises/reconcile"));
    if (r) {
      setResult(`Checked against the company system's payment records: ${r.kept} kept, ${r.missed} missed, ${r.unchanged} still upcoming.`);
      state.reload();
    }
  };

  return (
    <>
      <PageHeader title="Promises"
        description="Promises to pay that callers confirmed after Tumi read back the amount and date. A promise is marked Kept or Missed only from the company system's payment records, never because a date passed."
        actions={canSync ? <Button icon={RefreshCw} onClick={runSync} disabled={sync.pending}>{sync.pending ? "Checking…" : "Check against payments"}</Button> : undefined} />
      {(result || sync.error) && <div className="mb-s4"><Banner tone={sync.error ? "danger" : "info"} role="status">{sync.error ?? result}</Banner></div>}
      <Load state={state} what="promises">
        {(d) => (
          <>
            <div className="flex flex-wrap items-end gap-s3 mb-s4">
              <Segmented label="Filter by status" value={status} onChange={setStatus} options={[
                { value: "", label: "All", count: d.counts.upcoming + d.counts.kept + d.counts.missed },
                { value: "upcoming", label: "Upcoming", count: d.counts.upcoming },
                { value: "kept", label: "Kept", count: d.counts.kept },
                { value: "missed", label: "Missed", count: d.counts.missed },
              ]} />
              <Field label="Search" className="min-w-[240px]">
                <input className="t-input" type="search" placeholder="Promise ID or account" value={q} onChange={(e) => setQ(e.target.value)} />
              </Field>
              <span className="caption t-muted ml-auto">{d.last_sync ? `Last checked ${dateTime(d.last_sync)}` : "Not checked against payments yet"}</span>
            </div>
            {d.items.length === 0 ? (
              d.counts.upcoming + d.counts.kept + d.counts.missed === 0
                ? <EmptyState icon={Clock} title="No promises yet" body="When a caller agrees to pay later and confirms the read-back, the promise is recorded here with its call." />
                : <EmptyState icon={SearchX} title="No promises match" body="Try another status or search." />
            ) : (
              <div className="t-table-wrap t-table-scroll">
                <table className="t-table">
                  <thead><tr>
                    <th scope="col">Promise</th><th scope="col">Account</th><th scope="col" className="t-num">Amount</th><th scope="col">Due</th>
                    <th scope="col">Status</th><th scope="col">Evidence</th><th scope="col">Call</th><th scope="col">Recorded</th>
                  </tr></thead>
                  <tbody>
                    {d.items.map((p) => (
                      <tr key={p.id} aria-selected={p.id === focus}>
                        <td className="t-id">{p.id}<div className="t-cell-sub">{p.crm_ref}</div></td>
                        <td className="t-id">{p.account_no}</td>
                        <td className="t-num">{kwacha(p.amount)}</td>
                        <td className="whitespace-nowrap">{calendarDay(p.due_date)}</td>
                        <td><span className="inline-flex gap-s2 flex-wrap"><StatusChip status={p.status} />{p.is_mock && <MockTag />}</span></td>
                        <td><Evidence p={p} /></td>
                        <td className="t-id">{p.call_id ? <Link to={`/calls/${p.call_id}`}>{p.call_id}</Link> : "—"}</td>
                        <td className="t-id whitespace-nowrap">{dateTime(p.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </Load>
    </>
  );
}
