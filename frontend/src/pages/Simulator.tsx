import { Banknote, ExternalLink, FlaskConical, Headset, PhoneOff, Play, Send } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { GatewayTimeline, StepTrack, Transcript, Waveform } from "../components/calls";
import { Banner, Button, Card, DeniedState, EmptyState, ErrorState, Field, FormError, Load, MockTag, PageHeader, StatusChip } from "../components/ui";
import { calendarDay, kwacha } from "../format";
import { useAction, useApi, useCan, useDocumentTitle } from "../hooks";
import { useLiveEvents } from "../live";
import type { CallDetailT, MockAccount } from "../types";

const EXAMPLES = [
  "Nambala yanga ndi 100517",
  "Ndalipira kale pa Airtel koma magetsi yazima",
  "Ndilibe ndalama, nizalipila Lachisanu",
  "K100",
  "I need my unlock code",
  "Battery siikugwira ntchito usiku",
  "Ndifuna kulankhula ndi munthu",
  "Eya",
  "Ayi, zikomo",
];

const FLOW_ORDER = ["greeting", "verify", "menu", "promise_amount", "promise_date", "promise_confirm", "closing"];

export default function Simulator() {
  useDocumentTitle("Simulator");
  const canUse = useCan("simulator.use");
  const canPay = useCan("promises.reconcile");
  const accounts = useApi<{ mock: boolean; items: MockAccount[] }>("/simulator/accounts");
  const [phone, setPhone] = useState("");
  const [callId, setCallId] = useState<string | null>(null);
  const detail = useApi<CallDetailT>(callId ? `/calls/${callId}` : null);
  const [text, setText] = useState("");
  const start = useAction();
  const send = useAction();

  useEffect(() => {
    if (!phone && accounts.data?.items.length) setPhone(accounts.data.items[1]?.phone ?? accounts.data.items[0].phone);
  }, [accounts.data, phone]);

  useLiveEvents((e) => {
    if (!callId) return;
    if ((e.type === "call.updated" && e.call.id === callId) || (e.type === "call.turn" && e.call_id === callId)) detail.reload();
  });

  if (!canUse) {
    return (
      <>
        <PageHeader title="Simulator" />
        <DeniedState roles={["Admin", "Supervisor", "Agent"]} />
      </>
    );
  }

  const begin = async () => {
    const r = await start.run(() => api.post<{ call: { id: string } }>("/simulator/calls", { caller_phone: phone }));
    if (r) setCallId(r.call.id);
  };

  const submit = async (e?: FormEvent, value?: string) => {
    e?.preventDefault();
    const say = (value ?? text).trim();
    if (!say || !callId) return;
    const ok = await send.run(() => api.post(`/simulator/calls/${callId}/turns`, { text: say }));
    if (ok) {
      setText("");
      detail.reload();
    }
  };

  const hangUp = async () => {
    if (!callId) return;
    await send.run(() => api.post(`/simulator/calls/${callId}/hangup`));
    detail.reload();
  };

  const call = detail.data?.call;
  const ended = call?.status === "ended";
  const waiting = call?.status === "waiting_for_staff" || call?.status === "with_staff";
  const lastTurn = detail.data?.turns[detail.data.turns.length - 1];

  return (
    <>
      <PageHeader title="Simulator"
        description="Talk to Tumi by typing, as a caller would speak. Calls run the real call flow, gateway and rules against the mock company system, and are stored in Call history."
        meta={<MockTag />} />
      <div className="grid gap-s5 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="t-stack" style={{ gap: "var(--space-5)" }}>
          {!callId ? (
            <Card title="Start a test call" id="start">
              <Load state={accounts} what="mock accounts">
                {(a) => (
                  <div className="t-stack" style={{ gap: "var(--space-4)" }}>
                    <p className="body-sm t-muted">Choose who is calling. These demo accounts are made up and exist only in the mock company system.</p>
                    <div className="t-table-wrap">
                      <table className="t-table">
                        <thead><tr><th scope="col">Account</th><th scope="col">Caller</th><th scope="col">Phone</th><th scope="col" className="t-num">Balance</th><th scope="col">Paid until</th><th scope="col"><span className="t-sr">Choose</span></th></tr></thead>
                        <tbody>
                          {a.items.map((acc) => (
                            <tr key={acc.account_no} aria-selected={phone === acc.phone}>
                              <td className="t-id">{acc.account_no}</td>
                              <td>{acc.name}<div className="t-cell-sub">{acc.product}{acc.pending_payments ? " · payment pending" : ""}</div></td>
                              <td className="t-id">{acc.phone}</td>
                              <td className="t-num">{acc.paid_up ? <StatusChip status="kept" label="Paid up" /> : kwacha(acc.balance)}</td>
                              <td>{calendarDay(acc.paid_until)}</td>
                              <td><Button size="sm" variant={phone === acc.phone ? "primary" : "secondary"} aria-pressed={phone === acc.phone} onClick={() => setPhone(acc.phone)}>{phone === acc.phone ? "Selected" : "Select"}</Button></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div className="grid sm:grid-cols-[1fr_auto] gap-s3 items-end">
                      <Field label="Caller's phone number" help="Use an unlisted number to see how Tumi handles a caller it can't verify.">
                        <input className="t-input mono" value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" />
                      </Field>
                      <Button variant="primary" icon={Play} onClick={begin} disabled={start.pending || phone.length < 5}>{start.pending ? "Starting…" : "Start call"}</Button>
                    </div>
                    <FormError message={start.error} />
                  </div>
                )}
              </Load>
            </Card>
          ) : (
            <Card id="conv" title={<span className="inline-flex items-center gap-s3"><span className="mono">{callId}</span>{call && <StatusChip status={call.status === "ended" ? (call.outcome ?? "ended") : call.status} />}</span>}
              actions={<>
                <Link to={`/calls/${callId}`} className="t-btn t-btn--ghost t-btn--sm"><ExternalLink className="t-icon" aria-hidden />Call detail</Link>
                {ended ? <Button size="sm" variant="primary" icon={Play} onClick={() => { setCallId(null); }}>New call</Button>
                  : <Button size="sm" icon={PhoneOff} onClick={hangUp} disabled={send.pending}>Hang up</Button>}
              </>}>
              {detail.data ? (
                <div className="t-stack" style={{ gap: "var(--space-4)" }}>
                  {!ended && <Waveform state={send.pending ? "caller" : lastTurn?.speaker === "agent" ? "agent" : "idle"} />}
                  <Transcript turns={detail.data.turns} live maxHeight="52vh" />
                  {waiting && (
                    <Banner tone="warning" icon={Headset}>
                      Tumi handed this call to staff: {call?.handover_reason} Keep typing as the caller; Tumi stays quiet. <Link to="/handovers">Open the handover queue</Link> to take it over.
                    </Banner>
                  )}
                  {ended ? (
                    <Banner tone="info">This call has ended ({call?.end_reason?.toLowerCase()}). It's stored in Call history.</Banner>
                  ) : (
                    <form onSubmit={submit} className="t-stack">
                      <FormError message={send.error} />
                      <div className="flex gap-s2">
                        <label htmlFor="sim-say" className="t-sr">What the caller says</label>
                        <input id="sim-say" className="t-input" placeholder="Type what the caller says, in Nyanja or English" value={text}
                          onChange={(e) => setText(e.target.value)} autoComplete="off" autoFocus />
                        <Button type="submit" variant="primary" icon={Send} disabled={send.pending || !text.trim()}>Say</Button>
                      </div>
                      <div className="flex flex-wrap gap-s2" aria-label="Example phrases">
                        {EXAMPLES.map((ex) => (
                          <button key={ex} type="button" className="t-chip t-chip--outline cursor-pointer" onClick={() => submit(undefined, ex)} disabled={send.pending}>{ex}</button>
                        ))}
                      </div>
                    </form>
                  )}
                </div>
              ) : detail.error ? <ErrorState error={detail.error} what="the call" onRetry={detail.reload} /> : <p className="body-sm t-muted">Connecting…</p>}
            </Card>
          )}
        </div>

        <div className="t-stack" style={{ gap: "var(--space-5)" }}>
          <Card title="Call flow" id="flow">
            {call && detail.data ? (
              <div className="t-stack">
                <p className="body-sm">Now: <strong>{detail.data.steps[call.step] ?? call.step}</strong></p>
                <StepTrack steps={detail.data.steps} current={call.step} order={FLOW_ORDER.includes(call.step) ? FLOW_ORDER : [...FLOW_ORDER.slice(0, 3), call.step]} />
                <p className="caption t-muted">Misunderstandings in a row: <span className="mono">{call.misunderstandings}</span> of 2 before handover.</p>
              </div>
            ) : <p className="body-sm t-muted">Start a call to follow the flow.</p>}
          </Card>
          <Card title="Gateway decisions" id="gw">
            {detail.data && detail.data.gateway.length > 0 ? <GatewayTimeline items={detail.data.gateway} />
              : <EmptyState icon={FlaskConical} title="No decisions yet" body="Every request Tumi makes for customer data appears here, allowed or denied, with the reason." />}
          </Card>
          {canPay && <MockPayment accounts={accounts.data?.items ?? []} />}
        </div>
      </div>
    </>
  );
}

function MockPayment({ accounts }: { accounts: MockAccount[] }) {
  const [account, setAccount] = useState("");
  const [amount, setAmount] = useState("");
  const [result, setResult] = useState<string | null>(null);
  const action = useAction();
  useEffect(() => { if (!account && accounts[0]) setAccount(accounts[0].account_no); }, [accounts, account]);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setResult(null);
    const r = await action.run(() => api.post<{ payment: { ref: string }; reconciled: { kept: number; missed: number } }>(
      "/simulator/payments", { account_no: account, amount: Number(amount), provider: "Airtel Money" }));
    if (r) {
      setResult(`Payment ${r.payment.ref} added to the mock company system. Promises checked: ${r.reconciled.kept} kept, ${r.reconciled.missed} missed.`);
      setAmount("");
    }
  };
  const amountError = amount && !(Number(amount) > 0) ? "Enter an amount above 0." : null;
  return (
    <Card title="Add a mock payment" id="pay">
      <form onSubmit={submit} className="t-stack" style={{ gap: "var(--space-4)" }}>
        <p className="body-sm t-muted">Records a payment in the mock company system, then checks promises against payment records. This is how a promise becomes Kept.</p>
        <div className="grid grid-cols-2 gap-s3">
          <Field label="Account">
            <select className="t-input" value={account} onChange={(e) => setAccount(e.target.value)}>
              {accounts.map((a) => <option key={a.account_no} value={a.account_no}>{a.account_no} · {a.name}</option>)}
            </select>
          </Field>
          <Field label="Amount (ZMW)" error={amountError}>
            <input className="t-input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </Field>
        </div>
        <FormError message={action.error} />
        {result && <Banner tone="info" role="status">{result}</Banner>}
        <div><Button type="submit" icon={Banknote} disabled={action.pending || !amount || !!amountError}>{action.pending ? "Adding…" : "Add payment"}</Button></div>
      </form>
    </Card>
  );
}
