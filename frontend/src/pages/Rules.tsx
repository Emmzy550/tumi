import { History, Lock, Save } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import { Banner, Button, Card, Field, FormError, Load, PageHeader } from "../components/ui";
import { dateTime } from "../format";
import { useAction, useApi, useCan, useDocumentTitle } from "../hooks";
import type { AuditT } from "../types";

interface Rules {
  promise_window_days: number;
  min_part_payment: number;
  max_promises_per_call: number;
  max_unlocks_per_call: number;
  max_payment_checks_per_call: number;
  low_confidence_threshold: number;
  unlock_only_when_paid_up: boolean;
  updated_at: string;
  updated_by: string | null;
}

type Form = Record<"promise_window_days" | "min_part_payment" | "max_promises_per_call" | "max_unlocks_per_call" | "max_payment_checks_per_call" | "confidence_pct", string>;

const toForm = (r: Rules): Form => ({
  promise_window_days: String(r.promise_window_days),
  min_part_payment: String(r.min_part_payment),
  max_promises_per_call: String(r.max_promises_per_call),
  max_unlocks_per_call: String(r.max_unlocks_per_call),
  max_payment_checks_per_call: String(r.max_payment_checks_per_call),
  confidence_pct: String(Math.round(r.low_confidence_threshold * 100)),
});

function validate(f: Form): Partial<Record<keyof Form, string>> {
  const e: Partial<Record<keyof Form, string>> = {};
  const int = (v: string) => /^\d+$/.test(v.trim());
  if (!int(f.promise_window_days) || +f.promise_window_days < 1 || +f.promise_window_days > 60) e.promise_window_days = "Enter whole days from 1 to 60.";
  if (f.min_part_payment.trim() === "" || isNaN(+f.min_part_payment) || +f.min_part_payment < 0) e.min_part_payment = "Enter an amount of 0 or more.";
  for (const k of ["max_promises_per_call", "max_unlocks_per_call", "max_payment_checks_per_call"] as const) {
    if (!int(f[k]) || +f[k] > 5) e[k] = "Enter a whole number from 0 to 5.";
  }
  if (!int(f.confidence_pct) || +f.confidence_pct < 30 || +f.confidence_pct > 95) e.confidence_pct = "Enter a percentage from 30 to 95.";
  return e;
}

export default function RulesPage() {
  useDocumentTitle("Rules");
  const state = useApi<{ rules: Rules; history: AuditT[] }>("/rules");
  const canEdit = useCan("rules.edit");
  const [form, setForm] = useState<Form | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const save = useAction();

  useEffect(() => { if (state.data && !form) setForm(toForm(state.data.rules)); }, [state.data, form]);

  const errors = form ? validate(form) : {};
  const dirty = form && state.data ? JSON.stringify(form) !== JSON.stringify(toForm(state.data.rules)) : false;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!form || Object.keys(errors).length) return;
    setSaved(null);
    const r = await save.run(() => api.put<{ changed: string[] }>("/rules", {
      promise_window_days: +form.promise_window_days, min_part_payment: +form.min_part_payment,
      max_promises_per_call: +form.max_promises_per_call, max_unlocks_per_call: +form.max_unlocks_per_call,
      max_payment_checks_per_call: +form.max_payment_checks_per_call, low_confidence_threshold: +form.confidence_pct / 100,
    }));
    if (r) {
      setSaved(r.changed.length ? `Saved ${r.changed.length} ${r.changed.length === 1 ? "change" : "changes"}. They apply to calls that start from now.` : "No changes to save.");
      setForm(null);
      state.reload();
    }
  };

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => f && { ...f, [k]: e.target.value });
  const field = (k: keyof Form, label: string, help: string, unit?: string) => (
    <Field label={unit ? `${label} (${unit})` : label} help={`${help} Changes are audited.`} error={form && dirty ? errors[k] : undefined}>
      <input className="t-input" inputMode="decimal" value={form?.[k] ?? ""} onChange={set(k)} disabled={!canEdit || save.pending} />
    </Field>
  );

  return (
    <>
      <PageHeader title="Rules" description="Your company's policy. Tumi checks every promise, unlock code and payment check against these rules through the permission gateway." />
      <Load state={state} what="rules">
        {(d) => (
          <div className="grid gap-s5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
            <Card title="Policy" id="policy">
              <form onSubmit={submit} className="t-stack" style={{ gap: "var(--space-5)" }} noValidate>
                {!canEdit && <Banner tone="info" icon={Lock}>Only Admins can change rules. You can see the current policy and its history.</Banner>}
                <div className="grid gap-s4 sm:grid-cols-2">
                  {field("promise_window_days", "Promise window", "Longest a customer can promise to pay, counted from the call.", "days")}
                  {field("min_part_payment", "Minimum part-payment", "Smallest promise Tumi accepts. Paying the full balance is always allowed.", "ZMW")}
                  {field("max_promises_per_call", "Promises per call", "How many promises one call can record.")}
                  {field("max_unlocks_per_call", "Unlock codes per call", "How many unlock codes one call can give.")}
                  {field("max_payment_checks_per_call", "Payment checks per call", "How many payment checks one call can open.")}
                  {field("confidence_pct", "Low-confidence threshold", "Below this, Tumi asks again; twice in a row hands the call to staff.", "%")}
                </div>
                <div className="t-card" style={{ background: "var(--surface-sunken)", padding: "var(--space-4)" }}>
                  <div className="flex items-start gap-s3">
                    <Lock className="t-icon mt-[2px]" aria-hidden />
                    <div>
                      <div className="label">Unlock only when paid up</div>
                      <p className="body-sm t-muted m-0 mt-s1">Always on. Tumi gives an unlock code only when the company system shows the account is paid up. This can't be switched off.</p>
                    </div>
                  </div>
                </div>
                <FormError message={save.error} />
                {saved && <Banner tone="info" role="status">{saved}</Banner>}
                {canEdit && (
                  <div className="flex flex-wrap gap-s2">
                    <Button type="submit" variant="primary" icon={Save} disabled={!dirty || save.pending || Object.keys(errors).length > 0}>{save.pending ? "Saving…" : "Save rules"}</Button>
                    <Button onClick={() => setForm(toForm(d.rules))} disabled={!dirty || save.pending}>Discard changes</Button>
                  </div>
                )}
                <p className="caption t-muted">Last changed {dateTime(d.rules.updated_at)}{d.rules.updated_by ? ` by ${d.rules.updated_by}` : ""}.</p>
              </form>
            </Card>
            <Card title="Change history" id="history">
              {d.history.length === 0 ? (
                <div className="flex items-start gap-s3 body-sm t-muted"><History className="t-icon mt-[2px]" aria-hidden />No changes yet. Every change will be listed here with who made it.</div>
              ) : (
                <ol className="t-timeline" aria-label="Rule changes">
                  {d.history.map((h) => (
                    <li key={h.id} className="t-timeline__item t-timeline__item--allowed">
                      <span className="t-timeline__mark" style={{ background: "var(--primary-subtle)", color: "var(--primary)" }}><History className="t-icon" aria-hidden /></span>
                      <div>
                        <div className="t-timeline__head"><span>{h.actor_name}</span><time dateTime={h.at}>{dateTime(h.at)}</time></div>
                        <div className="t-timeline__reason">{h.summary}</div>
                      </div>
                    </li>
                  ))}
                </ol>
              )}
            </Card>
          </div>
        )}
      </Load>
    </>
  );
}
