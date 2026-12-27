import { Check, Mic, PenLine, Undo2, Upload } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { api } from "../api";
import { Banner, Button, Card, Chip, Dialog, Field, FormError, Load, PageHeader, Segmented, StatusChip } from "../components/ui";
import { dateTime } from "../format";
import { useAction, useApi, useCan, useDocumentTitle } from "../hooks";
import type { LineT } from "../types";

type LocalLang = "ny" | "bem" | "toi" | "loz";
interface LinesT { languages: { id: LocalLang; label: string }[]; items: LineT[]; counts: Record<LocalLang, Record<string, number>> }
interface FlowT { nodes: { id: string; col: number; row: number; label: string; lines: string[] }[]; edges: { from: string; to: string; label: string }[] }

const placeholdersOf = (t: string) => Array.from(t.matchAll(/\{(\w+)\}/g), (m) => m[1]).sort();

function EditDialog({ line, lang, langLabel, onClose, onSaved }: { line: LineT; lang: LocalLang; langLabel: string; onClose: () => void; onSaved: () => void }) {
  const current = line.langs[lang];
  const [text, setText] = useState(current.text ?? "");
  const action = useAction();
  const found = placeholdersOf(text);
  const missing = line.placeholders.filter((p) => !found.includes(p));
  const extra = found.filter((p) => !line.placeholders.includes(p));
  const err = !text.trim() ? "Write the line." : missing.length ? `Add ${missing.map((p) => `{${p}}`).join(", ")}.` : extra.length ? `Remove ${extra.map((p) => `{${p}}`).join(", ")}: it isn't filled on this line.` : null;
  const save = async () => {
    if (err) return;
    if (await action.run(() => api.put(`/conversation/lines/${line.key}/${lang}`, { text }))) { onSaved(); onClose(); }
  };
  return (
    <Dialog title={`Edit ${langLabel} line`} onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={save} disabled={!!err || action.pending}>{action.pending ? "Saving…" : "Save as draft"}</Button></>}>
      <div>
        <div className="caption t-muted">English source</div>
        <p className="body m-0 mt-s1" lang="en">{line.en}</p>
      </div>
      <Field label={`${langLabel} line`} error={err && text ? err : null}
        help={line.placeholders.length ? `Keep these placeholders: ${line.placeholders.map((p) => `{${p}}`).join(", ")}. Saving makes the line a draft until a native speaker reviews it.` : "Saving makes the line a draft until a native speaker reviews it."}>
        <textarea className="t-input" lang={lang} rows={4} value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      {current.has_recording && <Banner tone="warning">Changing the text removes the current recording.</Banner>}
      <FormError message={action.error} />
    </Dialog>
  );
}

function LineCard({ line, lang, langLabel, canEdit, onChanged }: { line: LineT; lang: LocalLang; langLabel: string; canEdit: boolean; onChanged: () => void }) {
  const s = line.langs[lang];
  const [editing, setEditing] = useState(false);
  const action = useAction();
  const file = useRef<HTMLInputElement>(null);
  const [audioKey, setAudioKey] = useState(0);
  const setStatus = (status: "draft" | "reviewed") => action.run(() => api.post(`/conversation/lines/${line.key}/${lang}/status`, { status })).then((r) => r && onChanged());
  const upload = async (f: File) => {
    const form = new FormData();
    form.append("file", f);
    if (await action.run(() => api.post(`/conversation/lines/${line.key}/${lang}/recording`, form))) { setAudioKey((k) => k + 1); onChanged(); }
  };
  return (
    <li className="t-card" style={{ padding: "var(--space-4)" }}>
      <div className="flex flex-wrap items-center gap-s2 mb-s3">
        <span className="mono">{line.key}</span>
        {s.status ? <StatusChip status={s.status} /> : <Chip tone="outline">Not written</Chip>}
        {s.edited && <Chip tone="outline">Edited</Chip>}
        {line.note && <span className="caption t-muted">{line.note}</span>}
      </div>
      <div className="grid gap-s4 md:grid-cols-2">
        <div>
          <div className="caption t-muted mb-s1">{langLabel}</div>
          {s.text ? <p className="body m-0" lang={lang}>{s.text}</p> : <p className="body-sm t-muted m-0">No {langLabel} line yet. Callers in {langLabel} hear the Nyanja line until one is written and reviewed.</p>}
        </div>
        <div>
          <div className="caption t-muted mb-s1">English</div>
          <p className="body-sm t-muted m-0" lang="en">{line.en}</p>
        </div>
      </div>
      {s.has_recording && (
        <audio key={audioKey} className="w-full mt-s3" controls preload="none" src={`/api/conversation/lines/${line.key}/${lang}/recording?v=${audioKey}`}>
          Your browser can't play this recording.
        </audio>
      )}
      <div className="flex flex-wrap items-center gap-s2 mt-s3">
        {canEdit && <Button size="sm" icon={PenLine} onClick={() => setEditing(true)}>{s.text ? "Edit" : "Write line"}</Button>}
        {canEdit && s.status === "draft" && <Button size="sm" icon={Check} onClick={() => setStatus("reviewed")} disabled={action.pending}>Mark reviewed</Button>}
        {canEdit && (s.status === "reviewed" || s.status === "recorded") && (
          <>
            <input ref={file} type="file" accept="audio/*" className="t-sr" tabIndex={-1} aria-hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
            <Button size="sm" icon={s.has_recording ? Mic : Upload} onClick={() => file.current?.click()} disabled={action.pending}>{s.has_recording ? "Replace recording" : "Upload recording"}</Button>
            <Button size="sm" variant="ghost" icon={Undo2} onClick={() => setStatus("draft")} disabled={action.pending}>Back to draft</Button>
          </>
        )}
        {(s.reviewed_by || s.recording_by) && (
          <span className="caption t-muted ml-auto">
            {s.reviewed_by && `Reviewed by ${s.reviewed_by}`}{s.recording_by && ` · recorded by ${s.recording_by}`}{s.updated_at && ` · ${dateTime(s.updated_at)}`}
          </span>
        )}
      </div>
      {action.error && <p className="caption mt-s2" role="alert" style={{ color: "var(--danger)" }}>{action.error}</p>}
      {editing && <EditDialog line={line} lang={lang} langLabel={langLabel} onClose={() => setEditing(false)} onSaved={onChanged} />}
    </li>
  );
}

function FlowDiagram({ flow }: { flow: FlowT }) {
  const W = 168, H = 58, GX = 196, GY = 104, PAD = 24;
  const minCol = Math.min(...flow.nodes.map((n) => n.col));
  const pos = Object.fromEntries(flow.nodes.map((n) => [n.id, { x: PAD + (n.col - minCol) * GX, y: PAD + n.row * GY }]));
  const width = PAD * 2 + (Math.max(...flow.nodes.map((n) => n.col)) - minCol) * GX + W;
  const height = PAD * 2 + Math.max(...flow.nodes.map((n) => n.row)) * GY + H;
  // "Back to the menu" edges are shown as a ↩ marker on the node instead of a line.
  const menuRow = flow.nodes.find((n) => n.id === "menu")?.row ?? 0;
  const returnsToMenu = new Set(flow.edges.filter((e) => e.to === "menu" && (pos[e.from]?.y ?? 0) > PAD + menuRow * GY).map((e) => e.from));
  const drawn = flow.edges.filter((e) => !(e.to === "menu" && returnsToMenu.has(e.from)));
  return (
    <figure className="m-0">
      <div className="overflow-x-auto">
        <svg className="t-flow" viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="img"
          aria-label="Call flow diagram. The same transitions are listed below.">
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" /></marker>
          </defs>
          {drawn.map((e, i) => {
            const a = pos[e.from], b = pos[e.to];
            if (!a || !b) return null;
            let d: string;
            let back = false;
            if (a.y === b.y) {
              // same row: straight across, side to side
              const leftward = b.x < a.x;
              const y = a.y + H / 2;
              d = `M${leftward ? a.x : a.x + W},${y} L${leftward ? b.x + W : b.x},${y}`;
            } else if (b.y > a.y) {
              const x1 = a.x + W / 2, y1 = a.y + H, x2 = b.x + W / 2, y2 = b.y;
              d = `M${x1},${y1} C${x1},${(y1 + y2) / 2} ${x2},${(y1 + y2) / 2} ${x2},${y2}`;
            } else {
              // upward: loop round the right-hand side, dashed
              back = true;
              const sx = a.x + W, ex = b.x + W, y1 = a.y + H / 2, y2 = b.y + H / 2;
              d = `M${sx},${y1} C${sx + 56},${y1} ${ex + 56},${y2} ${ex},${y2}`;
            }
            return (
              <g className="edge" key={i}>
                <title>{`${e.from} → ${e.to}: ${e.label}`}</title>
                <path d={d} markerEnd="url(#arrow)" strokeDasharray={back ? "4 3" : undefined} />
              </g>
            );
          })}
          {flow.nodes.map((n) => {
            const p = pos[n.id];
            return (
              <g key={n.id} className={`node ${n.id === "handover" ? "handover" : n.id === "greeting" ? "start" : ""}`} transform={`translate(${p.x},${p.y})`}>
                <rect width={W} height={H} rx="10" />
                <text x={W / 2} y={24} textAnchor="middle">{n.label}</text>
                <text className="sub" x={W / 2} y={42} textAnchor="middle">
                  {n.lines.length ? `${n.lines.length} line${n.lines.length > 1 ? "s" : ""}` : "no lines"}{returnsToMenu.has(n.id) ? " · ↩ request" : ""}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      <figcaption className="mt-s4">
        <h3 className="label mb-s2">Transitions</h3>
        <ul className="grid gap-x-s5 gap-y-s1 sm:grid-cols-2 m-0 p-0 list-none body-sm">
          {flow.edges.map((e, i) => {
            const label = (id: string) => flow.nodes.find((n) => n.id === id)?.label ?? id;
            return <li key={i}><span className="t-muted">{label(e.from)} → {label(e.to)}:</span> {e.label}</li>;
          })}
        </ul>
      </figcaption>
    </figure>
  );
}

export default function Conversation() {
  useDocumentTitle("Conversation");
  const lines = useApi<LinesT>("/conversation/lines");
  const flow = useApi<FlowT>("/conversation/flow");
  const canEdit = useCan("lines.edit");
  const [tab, setTab] = useState<"lines" | "flow">("lines");
  const [lang, setLang] = useState<LocalLang>("ny");
  const [status, setStatus] = useState<"" | "draft" | "reviewed" | "recorded" | "missing">("");

  const grouped = useMemo(() => {
    const out: { step: string; label: string; items: LineT[] }[] = [];
    for (const l of lines.data?.items ?? []) {
      const st = l.langs[lang].status ?? "missing";
      if (status && st !== status) continue;
      const g = out.find((x) => x.step === l.step);
      if (g) g.items.push(l); else out.push({ step: l.step, label: l.step_label, items: [l] });
    }
    return out;
  }, [lines.data, lang, status]);

  return (
    <>
      <PageHeader title="Conversation" description="Every line Tumi says, in each language beside the English. Lines stay Draft until a native speaker reviews them." />
      <div className="t-tabs mb-s5" role="tablist" aria-label="Conversation views">
        <button role="tab" className="t-tab" aria-selected={tab === "lines"} onClick={() => setTab("lines")} id="tab-lines" aria-controls="panel-lines">Lines</button>
        <button role="tab" className="t-tab" aria-selected={tab === "flow"} onClick={() => setTab("flow")} id="tab-flow" aria-controls="panel-flow">Call flow</button>
      </div>
      {tab === "lines" ? (
        <div role="tabpanel" id="panel-lines" aria-labelledby="tab-lines">
          <Load state={lines} what="the conversation lines">
            {(d) => {
              const c = d.counts[lang];
              const langLabel = d.languages.find((l) => l.id === lang)?.label ?? lang;
              return (
                <div className="t-stack" style={{ gap: "var(--space-5)" }}>
                  <Banner tone="warning" icon={PenLine}>
                    The Nyanja lines are drafts written for Lusaka Nyanja mixed with English. They are not final until a native speaker reviews each one. Bemba, Tonga and Lozi lines are written by your reviewers; until then callers hear Nyanja.
                  </Banner>
                  <div className="flex flex-wrap items-center gap-s3">
                    <Segmented label="Language" value={lang} onChange={setLang} options={d.languages.map((l) => ({ value: l.id, label: l.label }))} />
                    <Segmented label="Review status" value={status} onChange={setStatus} options={[
                      { value: "", label: "All" }, { value: "draft", label: "Draft", count: c.draft }, { value: "reviewed", label: "Reviewed", count: c.reviewed },
                      { value: "recorded", label: "Recorded", count: c.recorded }, { value: "missing", label: "Not written", count: c.missing },
                    ]} />
                    {!canEdit && <span className="caption t-muted">Supervisors and Admins can edit lines.</span>}
                  </div>
                  {grouped.length === 0 ? <p className="body-sm t-muted">No {langLabel} lines with this status.</p> : grouped.map((g) => (
                    <section key={g.step} aria-labelledby={`step-${g.step}`}>
                      <h2 className="heading mb-s3" id={`step-${g.step}`}>{g.label}</h2>
                      <ul className="t-stack m-0 p-0 list-none">
                        {g.items.map((l) => <LineCard key={`${l.key}-${lang}`} line={l} lang={lang} langLabel={langLabel} canEdit={canEdit} onChanged={lines.reload} />)}
                      </ul>
                    </section>
                  ))}
                </div>
              );
            }}
          </Load>
        </div>
      ) : (
        <div role="tabpanel" id="panel-flow" aria-labelledby="tab-flow">
          <Card title="Call flow" id="flowcard" actions={<span className="caption t-muted">↩ request: returns to “Listening for request” when done. Dashed: goes back a step.</span>}>
            <Load state={flow} what="the call flow">{(f) => <FlowDiagram flow={f} />}</Load>
          </Card>
        </div>
      )}
    </>
  );
}
