import { KeyRound, Phone, Plus, RefreshCw, Save, ShieldCheck, Trash2, UserPlus, Users } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { IntegrationCard } from "../components/calls";
import { Banner, Button, Card, Chip, Dialog, EmptyState, Field, FormError, Load, PageHeader } from "../components/ui";
import { dateTime } from "../format";
import { useAction, useApi, useCan, useDocumentTitle, useMe } from "../hooks";
import type { Integration, Role } from "../types";

interface SettingsT { company: { name: string; retention_days: number; staff_transfer_number: string | null }; numbers: { id: string; e164: string; label: string; created_at: string }[]; data_policy: string[] }
interface Member { id: string; email: string; name: string; role: Role; role_label: string; active: boolean; last_login_at: string | null }

const TABS = [
  { id: "phone", label: "Phone" }, { id: "integrations", label: "Integrations" },
  { id: "team", label: "Team" }, { id: "data", label: "Data and retention" },
] as const;
type TabId = (typeof TABS)[number]["id"];

const ROLE_HELP: Record<Role, string> = {
  admin: "Rules, team, integrations and everything else",
  supervisor: "Take over live calls, edit lines, check promises",
  agent: "Handover queue, tickets, simulator",
  viewer: "Read only",
};

function Numbers({ s, reload }: { s: SettingsT; reload: () => void }) {
  const canEdit = useCan("settings.edit");
  const [e164, setE164] = useState("");
  const [label, setLabel] = useState("");
  const [transfer, setTransfer] = useState(s.company.staff_transfer_number ?? "");
  const add = useAction();
  const del = useAction();
  const save = useAction();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (await add.run(() => api.post("/settings/numbers", { e164: e164.trim(), label: label.trim() }))) { setE164(""); setLabel(""); reload(); }
  };
  return (
    <div className="grid gap-s5 lg:grid-cols-2">
      <Card title="Numbers Tumi answers" id="nums">
        {s.numbers.length === 0 ? (
          <EmptyState icon={Phone} title="No phone numbers" body="Add the Twilio number customers call. Calls to it are routed to your company." />
        ) : (
          <ul className="t-stack m-0 p-0 list-none">
            {s.numbers.map((n) => (
              <li key={n.id} className="flex flex-wrap items-center gap-s3">
                <span className="mono">{n.e164}</span><span className="body-sm">{n.label}</span>
                {canEdit && <Button size="sm" variant="ghost" icon={Trash2} className="ml-auto" disabled={del.pending}
                  onClick={async () => { if (window.confirm(`Remove ${n.e164}? Calls to it will no longer reach Tumi.`) && await del.run(() => api.del(`/settings/numbers/${n.id}`))) reload(); }}>Remove</Button>}
              </li>
            ))}
          </ul>
        )}
        <FormError message={del.error} />
        {canEdit && (
          <form onSubmit={submit} className="t-stack mt-s5" style={{ gap: "var(--space-4)" }}>
            <div className="grid gap-s3 sm:grid-cols-2">
              <Field label="Number" help="International format, like +260211123456."><input className="t-input mono" value={e164} onChange={(e) => setE164(e.target.value)} inputMode="tel" /></Field>
              <Field label="Label" help="For example “Main line”."><input className="t-input" value={label} onChange={(e) => setLabel(e.target.value)} /></Field>
            </div>
            <FormError message={add.error} />
            <div><Button type="submit" icon={Plus} disabled={add.pending || !e164 || !label}>Add number</Button></div>
          </form>
        )}
      </Card>
      <Card title="Staff transfer number" id="transfer">
        <form className="t-stack" style={{ gap: "var(--space-4)" }} onSubmit={async (e) => { e.preventDefault(); if (await save.run(() => api.put("/settings", { staff_transfer_number: transfer }))) reload(); }}>
          <p className="body-sm t-muted m-0">When staff take over a phone call, Twilio transfers the caller to this number. Simulator calls are taken over in the browser.</p>
          <Field label="Transfer to"><input className="t-input mono" value={transfer} onChange={(e) => setTransfer(e.target.value)} disabled={!canEdit} inputMode="tel" placeholder="+260971234567" /></Field>
          <FormError message={save.error} />
          {canEdit && <div><Button type="submit" icon={Save} disabled={save.pending || transfer === (s.company.staff_transfer_number ?? "")}>Save number</Button></div>}
        </form>
      </Card>
    </div>
  );
}

/** The phone line's real status: "Not connected" with setup steps until Twilio is configured. */
function RecordingLine() {
  const state = useApi<{ mode: string; items: Integration[] }>("/integrations");
  return (
    <Load state={state} what="the phone line status" skeleton={<div className="t-card"><p className="body-sm t-muted m-0">Checking the phone line…</p></div>}>
      {(d) => {
        const twilio = d.items.find((i) => i.id === "twilio");
        return twilio ? <IntegrationCard item={twilio} /> : null;
      }}
    </Load>
  );
}

function Integrations() {
  const state = useApi<{ mode: string; items: Integration[] }>("/integrations");
  const canCheck = useCan("integrations.manage");
  const [checking, setChecking] = useState(false);
  const recheck = async () => {
    setChecking(true);
    try { const d = await api.get<{ mode: string; items: Integration[] }>("/integrations?refresh=true"); state.setData(() => d); } finally { setChecking(false); }
  };
  return (
    <div className="t-stack" style={{ gap: "var(--space-4)" }}>
      <div className="flex flex-wrap items-center justify-between gap-s3">
        <p className="body-sm t-muted m-0">Status comes from a real check on the server. Keys and tokens stay on the server and are never shown here.</p>
        {canCheck && <Button size="sm" icon={RefreshCw} onClick={recheck} disabled={checking}>{checking ? "Checking…" : "Check again"}</Button>}
      </div>
      <Load state={state} what="integrations">
        {(d) => <div className="t-stack">{d.items.map((i) => <IntegrationCard key={i.id} item={i} />)}</div>}
      </Load>
    </div>
  );
}

function AddMember({ roles, onClose, onSaved }: { roles: { id: Role; label: string }[]; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ email: "", name: "", role: "agent" as Role, password: "" });
  const action = useAction();
  const pwErr = f.password && f.password.length < 10 ? "Use at least 10 characters." : null;
  const save = async () => { if (await action.run(() => api.post("/team", f))) { onSaved(); onClose(); } };
  return (
    <Dialog title="Add team member" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" icon={UserPlus} onClick={save} disabled={action.pending || !f.email || !f.name || !f.password || !!pwErr}>{action.pending ? "Adding…" : "Add member"}</Button></>}>
      <Field label="Name"><input className="t-input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <Field label="Email"><input className="t-input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
      <Field label="Role" help={ROLE_HELP[f.role]}>
        <select className="t-input" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}>{roles.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}</select>
      </Field>
      <Field label="Temporary password" help="Share it with them privately. At least 10 characters." error={pwErr}>
        <input className="t-input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
      </Field>
      <FormError message={action.error} />
    </Dialog>
  );
}

function ResetPassword({ member, onClose }: { member: Member; onClose: () => void }) {
  const [pw, setPw] = useState("");
  const [done, setDone] = useState(false);
  const action = useAction();
  const err = pw && pw.length < 10 ? "Use at least 10 characters." : null;
  const save = async () => { if (await action.run(() => api.patch(`/team/${member.id}`, { password: pw }))) setDone(true); };
  return (
    <Dialog title={`Reset password for ${member.name}`} onClose={onClose}
      footer={done ? <Button variant="primary" onClick={onClose}>Done</Button>
        : <><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={save} disabled={action.pending || !pw || !!err}>{action.pending ? "Saving…" : "Set new password"}</Button></>}>
      {done ? (
        <Banner tone="info" role="status">Password changed. {member.name} has been signed out everywhere; share the new password with them privately.</Banner>
      ) : (
        <>
          <p className="body-sm t-muted m-0">Set a temporary password and share it with {member.name} privately. They will be signed out of every device.</p>
          <Field label="New password" help="At least 10 characters." error={err}>
            <input className="t-input" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />
          </Field>
          <FormError message={action.error} />
        </>
      )}
    </Dialog>
  );
}

function Team() {
  const me = useMe();
  const state = useApi<{ items: Member[]; roles: { id: Role; label: string }[] }>("/team");
  const canEdit = useCan("team.manage");
  const [adding, setAdding] = useState(false);
  const [resetting, setResetting] = useState<Member | null>(null);
  const action = useAction();
  const patch = async (id: string, body: Record<string, unknown>) => { if (await action.run(() => api.patch(`/team/${id}`, body))) state.reload(); };
  return (
    <Card title="Team members" id="team" pad={false} actions={canEdit ? <Button size="sm" icon={UserPlus} onClick={() => setAdding(true)}>Add member</Button> : undefined}>
      <div className="px-s5 pb-s5 t-stack">
        <FormError message={action.error} />
        <Load state={state} what="your team">
          {(d) => d.items.length === 0 ? <EmptyState icon={Users} title="No team members" body="Add the people who will watch calls and follow up." /> : (
            <div className="t-table-wrap">
              <table className="t-table">
                <thead><tr><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Role</th><th scope="col">Access</th><th scope="col">Last sign-in</th>{canEdit && <th scope="col">Password</th>}</tr></thead>
                <tbody>
                  {d.items.map((m) => (
                    <tr key={m.id}>
                      <td>{m.name}{m.id === me.user.id && <span className="t-cell-sub"> (you)</span>}</td>
                      <td>{m.email}</td>
                      <td style={{ minWidth: 160 }}>
                        {canEdit ? (
                          <select className="t-input" aria-label={`Role for ${m.name}`} value={m.role} disabled={action.pending} onChange={(e) => patch(m.id, { role: e.target.value })}>
                            {d.roles.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
                          </select>
                        ) : m.role_label}
                      </td>
                      <td>
                        {canEdit && m.id !== me.user.id ? (
                          <Button size="sm" variant={m.active ? "secondary" : "primary"} disabled={action.pending}
                            onClick={() => patch(m.id, { active: !m.active })}>{m.active ? "Remove access" : "Restore access"}</Button>
                        ) : m.active ? <Chip tone="success">Active</Chip> : <Chip tone="outline">No access</Chip>}
                      </td>
                      <td className="t-id">{dateTime(m.last_login_at)}</td>
                      {canEdit && <td><Button size="sm" icon={KeyRound} onClick={() => setResetting(m)} aria-label={`Reset password for ${m.name}`}>Reset</Button></td>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Load>
        <ul className="m-0 p-0 list-none grid sm:grid-cols-2 gap-s2 caption t-muted">
          {(Object.keys(ROLE_HELP) as Role[]).map((r) => <li key={r}><strong className="label" style={{ color: "var(--ink)" }}>{r[0].toUpperCase() + r.slice(1)}</strong>: {ROLE_HELP[r]}</li>)}
        </ul>
      </div>
      {adding && state.data && <AddMember roles={state.data.roles} onClose={() => setAdding(false)} onSaved={state.reload} />}
      {resetting && <ResetPassword member={resetting} onClose={() => setResetting(null)} />}
    </Card>
  );
}

function DataRetention({ s, reload }: { s: SettingsT; reload: () => void }) {
  const canEdit = useCan("settings.edit");
  const [days, setDays] = useState(String(s.company.retention_days));
  const action = useAction();
  const [done, setDone] = useState(false);
  useEffect(() => setDays(String(s.company.retention_days)), [s.company.retention_days]);
  const err = !/^\d+$/.test(days) || +days < 7 || +days > 3650 ? "Enter whole days from 7 to 3650." : null;
  return (
    <div className="grid gap-s5 lg:grid-cols-2">
      <Card title="Retention period" id="ret">
        <form className="t-stack" style={{ gap: "var(--space-4)" }} onSubmit={async (e) => {
          e.preventDefault(); setDone(false);
          if (!err && await action.run(() => api.put("/settings", { retention_days: +days }))) { setDone(true); reload(); }
        }}>
          <Field label="Keep recordings for (days)" error={days !== String(s.company.retention_days) ? err : null}
            help="After this, recordings are deleted automatically, files included. Changes are audited and apply to existing recordings.">
            <input className="t-input" inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value)} disabled={!canEdit} />
          </Field>
          <FormError message={action.error} />
          {done && <Banner tone="info" role="status">Saved. Recordings are now kept for {s.company.retention_days} days.</Banner>}
          {canEdit ? <div><Button type="submit" variant="primary" icon={Save} disabled={action.pending || !!err || days === String(s.company.retention_days)}>Save retention</Button></div>
            : <p className="caption t-muted">Only Admins can change the retention period.</p>}
        </form>
      </Card>
      <Card title="Data policy" id="policy">
        <ul className="t-stack m-0 p-0 list-none">
          {s.data_policy.map((line) => <li key={line} className="flex items-start gap-s2 body-sm"><ShieldCheck className="t-icon mt-[2px]" style={{ color: "var(--primary)" }} aria-hidden />{line}</li>)}
        </ul>
      </Card>
    </div>
  );
}

export default function SettingsPage() {
  useDocumentTitle("Settings");
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab") === "numbers" ? "phone" : params.get("tab");
  const tab = (TABS.some((t) => t.id === raw) ? raw : "phone") as TabId;
  const state = useApi<SettingsT>("/settings");
  const canEdit = useCan("settings.edit");
  return (
    <>
      <PageHeader title="Settings" description={canEdit ? "Phone numbers, integrations, your team and how long recordings are kept." : "You can view settings. Only Admins can change them."} />
      <div className="t-tabs mb-s5" role="tablist" aria-label="Settings sections">
        {TABS.map((t) => (
          <button key={t.id} role="tab" id={`tab-${t.id}`} aria-controls={`panel-${t.id}`} aria-selected={tab === t.id} className="t-tab"
            onClick={() => setParams({ tab: t.id }, { replace: true })}>{t.label}</button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "integrations" ? <Integrations /> : tab === "team" ? <Team /> : (
          <Load state={state} what="settings">
            {(s) => tab === "phone"
              ? <div className="t-stack" style={{ gap: "var(--space-5)" }}><RecordingLine /><Numbers s={s} reload={state.reload} /></div>
              : <DataRetention s={s} reload={state.reload} />}
          </Load>
        )}
      </div>
    </>
  );
}
