import { SearchX, Ticket as TicketIcon, Wrench, Banknote } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, qs } from "../api";
import { Banner, EmptyState, Load, MockTag, PageHeader, Segmented, StatusChip } from "../components/ui";
import { dateTime } from "../format";
import { useApi, useCan, useDocumentTitle } from "../hooks";
import { useLiveEvents } from "../live";
import type { TicketT } from "../types";

interface ListT { items: TicketT[]; staff: { id: string; name: string }[] }
type StatusF = "open,in_progress" | "open" | "in_progress" | "resolved" | "";

function TicketRow({ t, staff, canEdit, focus, onSaved }: { t: TicketT; staff: ListT["staff"]; canEdit: boolean; focus: boolean; onSaved: (t: TicketT) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async (body: Record<string, unknown>) => {
    setSaving(true);
    setError(null);
    try {
      onSaved(await api.patch<TicketT>(`/tickets/${t.id}`, body));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <tr aria-selected={focus}>
      <td className="t-id">{t.id}<div className="t-cell-sub">{t.crm_ref}</div></td>
      <td className="whitespace-nowrap">
        <span className="inline-flex items-center gap-s1">{t.kind === "fault" ? <Wrench className="t-icon" aria-hidden /> : <Banknote className="t-icon" aria-hidden />}{t.kind === "fault" ? "Fault" : "Payment check"}</span>
        {t.is_mock && <div className="mt-s1"><MockTag /></div>}
      </td>
      <td className="t-id">{t.account_no ?? "—"}</td>
      <td style={{ minWidth: 260 }}>{t.summary}{error && <div className="caption" role="alert" style={{ color: "var(--danger)" }}>{error}</div>}</td>
      <td style={{ minWidth: 170 }}>
        {canEdit ? (
          <select className="t-input" aria-label={`Owner of ${t.id}`} value={t.owner_id ?? ""} disabled={saving}
            onChange={(e) => save(e.target.value ? { owner_id: e.target.value } : { clear_owner: true })}>
            <option value="">Unassigned</option>
            {staff.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        ) : (t.owner_name ?? <span className="t-muted">Unassigned</span>)}
      </td>
      <td style={{ minWidth: 150 }}>
        {canEdit ? (
          <select className="t-input" aria-label={`Status of ${t.id}`} value={t.status} disabled={saving} onChange={(e) => save({ status: e.target.value })}>
            <option value="open">Open</option>
            <option value="in_progress">In progress</option>
            <option value="resolved">Resolved</option>
          </select>
        ) : <StatusChip status={t.status} />}
        {t.status === "resolved" && t.resolved_by && <div className="t-cell-sub">by {t.resolved_by}</div>}
      </td>
      <td className="t-id whitespace-nowrap">{dateTime(t.created_at)}</td>
      <td className="t-id">{t.call_id ? <Link to={`/calls/${t.call_id}`}>{t.call_id}</Link> : "—"}</td>
    </tr>
  );
}

export default function Tickets() {
  useDocumentTitle("Tickets");
  const [params] = useSearchParams();
  const focus = params.get("focus");
  const [status, setStatus] = useState<StatusF>(focus ? "" : "open,in_progress");
  const [kind, setKind] = useState<"" | "fault" | "payment_check">("");
  const [owner, setOwner] = useState<"" | "me" | "none">("");
  const state = useApi<ListT>(`/tickets${qs({ status, kind, owner })}`);
  const canEdit = useCan("tickets.update");
  useLiveEvents((e) => { if (e.type === "ticket.created" || e.type === "ticket.updated" || e.type === "reconnected") state.reload(); });

  return (
    <>
      <PageHeader title="Tickets" description="Faults and payment checks Tumi opened during calls. A ticket is resolved only when someone on your team marks it resolved." />
      <div className="flex flex-wrap gap-s3 mb-s4">
        <Segmented label="Status" value={status} onChange={setStatus} options={[
          { value: "open,in_progress", label: "Needs action" }, { value: "open", label: "Open" },
          { value: "in_progress", label: "In progress" }, { value: "resolved", label: "Resolved" }, { value: "", label: "All" },
        ]} />
        <Segmented label="Kind" value={kind} onChange={setKind} options={[
          { value: "", label: "All kinds" }, { value: "fault", label: "Faults" }, { value: "payment_check", label: "Payment checks" },
        ]} />
        <Segmented label="Owner" value={owner} onChange={setOwner} options={[
          { value: "", label: "Anyone" }, { value: "me", label: "Mine" }, { value: "none", label: "Unassigned" },
        ]} />
      </div>
      {!canEdit && <div className="mb-s4"><Banner tone="info">You can view tickets. Agents, Supervisors and Admins can assign and update them.</Banner></div>}
      <Load state={state} what="tickets">
        {(d) => d.items.length === 0 ? (
          status === "open,in_progress" && !kind && !owner
            ? <EmptyState icon={TicketIcon} title="Nothing needs action" body="When Tumi logs a fault or opens a payment check, the ticket appears here with its call." />
            : <EmptyState icon={SearchX} title="No tickets match" body="Try a different status, kind or owner." />
        ) : (
          <div className="t-table-wrap t-table-scroll">
            <table className="t-table">
              <thead><tr>
                <th scope="col">Ticket</th><th scope="col">Kind</th><th scope="col">Account</th><th scope="col">Summary</th>
                <th scope="col">Owner</th><th scope="col">Status</th><th scope="col">Opened</th><th scope="col">Call</th>
              </tr></thead>
              <tbody>
                {d.items.map((t) => (
                  <TicketRow key={t.id} t={t} staff={d.staff} canEdit={canEdit} focus={t.id === focus}
                    onSaved={(nt) => state.setData((prev) => prev && { ...prev, items: prev.items.map((x) => (x.id === nt.id ? nt : x)) })} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Load>
    </>
  );
}
