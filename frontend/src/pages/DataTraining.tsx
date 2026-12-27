import { BarChart3, Database, FileAudio, Layers, PenLine, Phone, Plus, ShieldCheck, Upload, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Banner, Button, Card, Chip, Dialog, EmptyState, Field, FormError, Load, PageHeader, StatTile, StatusChip, SkeletonRows } from "../components/ui";
import { calendarDay, dateTime, LANG_LABEL, langLabel } from "../format";
import { useAction, useApi, useCan, useDocumentTitle, useMe } from "../hooks";
import type { RecordingT } from "../types";

interface Summary { recordings: number; minutes: number; by_transcription: Record<string, number>; by_consent: Record<string, number>; datasets: number; benchmarks: number; usable: number }
interface Dataset { id: string; name: string; counts: Record<string, number>; size: number; notes: string | null; created_by: string; created_at: string }
interface Bench { id: number; dataset: string | null; model: string; language: string; speaker_group: string; wer: number; utterances: number; created_by: string; created_at: string }

const TRANSCRIPTION: Record<string, ["outline" | "warning" | "success", string]> = {
  not_started: ["outline", "Not started"], machine_draft: ["warning", "Machine draft"], human_reviewed: ["success", "Human reviewed"],
};

const AUDIO_EXTS = [".wav", ".mp3", ".m4a", ".ogg"];
const MAX_FILES = 20;
const MAX_BYTES = 50 * 1024 * 1024;
const fileSize = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

// --- one-line data-policy notice, dismissible per user (remembered on the server) ---------------

function PolicyNotice() {
  const me = useMe();
  const [hidden, setHidden] = useState(me.preferences.data_policy_notice_dismissed);
  const [error, setError] = useState(false);
  if (hidden) return null;
  const dismiss = async () => {
    setHidden(true);
    try {
      await api.put("/me/preferences", { data_policy_notice_dismissed: true });
    } catch {
      setHidden(false);
      setError(true);
    }
  };
  return (
    <div className="t-notice mb-s5" role="note">
      <ShieldCheck className="t-icon" aria-hidden />
      <span className="t-notice__text">
        Recordings are never sold and are deleted after the retention period.{" "}
        <Link to="/settings?tab=data">Learn more</Link>
        {error && <span className="t-muted"> · Couldn't save that. Try again.</span>}
      </span>
      <button type="button" className="t-btn t-btn--ghost t-btn--sm" aria-label="Dismiss this notice" onClick={dismiss}>
        <X className="t-icon" aria-hidden />
      </button>
    </div>
  );
}

// --- upload dialog ---------------------------------------------------------------------------------

function UploadDialog({ onClose, onDone }: { onClose: () => void; onDone: (n: number) => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [consent, setConsent] = useState("");
  const [language, setLanguage] = useState("ny");
  const [touched, setTouched] = useState(false);
  const action = useAction();

  const bad = files.filter((f) => !AUDIO_EXTS.some((x) => f.name.toLowerCase().endsWith(x)));
  const big = files.filter((f) => f.size > MAX_BYTES);
  const fileError = files.length > MAX_FILES ? `Choose up to ${MAX_FILES} files at a time.`
    : bad.length ? `${bad[0].name} isn't a WAV, MP3, M4A or OGG file.`
    : big.length ? `${big[0].name} is larger than 50 MB.` : null;
  const consentError = touched && !consent.trim() ? "Enter the consent form number for this batch." : null;
  const ready = files.length > 0 && !fileError && consent.trim().length > 0;

  const submit = async () => {
    setTouched(true);
    if (!ready) return;
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    form.append("consent_form", consent.trim());
    form.append("language", language);
    const r = await action.run(() => api.post<{ items: unknown[] }>("/training/uploads", form));
    if (r) { onDone(r.items.length); onClose(); }
  };

  return (
    <Dialog title="Upload recordings" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button>
        <Button variant="primary" icon={Upload} onClick={submit} disabled={action.pending || !ready}>{action.pending ? "Uploading…" : files.length ? `Upload ${files.length} ${files.length === 1 ? "file" : "files"}` : "Upload"}</Button></>}>
      <p className="body-sm t-muted m-0">Upload recordings collected with signed consent forms. Each batch is stored with its consent form number and deleted after the retention period.</p>
      <Field label="Audio files" help="WAV, MP3, M4A or OGG, up to 20 files of 50 MB each." error={fileError}>
        <input className="t-input" type="file" multiple accept=".wav,.mp3,.m4a,.ogg,audio/wav,audio/mpeg,audio/mp4,audio/ogg"
          style={{ paddingTop: 6 }} onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
      </Field>
      {files.length > 0 && (
        <ul className="m-0 p-0 list-none caption t-muted" aria-label="Chosen files">
          {files.map((f) => <li key={f.name + f.size} className="flex justify-between gap-s3"><span className="truncate">{f.name}</span><span className="mono">{fileSize(f.size)}</span></li>)}
        </ul>
      )}
      <div className="grid gap-s3 sm:grid-cols-2">
        <Field label="Consent form number" help="Required for every batch, e.g. CF-2026-014." error={consentError}>
          <input className="t-input mono" value={consent} maxLength={60} onBlur={() => setTouched(true)} onChange={(e) => setConsent(e.target.value)} />
        </Field>
        <Field label="Language spoken">
          <select className="t-input" value={language} onChange={(e) => setLanguage(e.target.value)}>
            {Object.entries(LANG_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
      </div>
      <FormError message={action.error} />
    </Dialog>
  );
}

function UploadButton({ onUploaded, variant = "primary", size = "md" }: { onUploaded: (n: number) => void; variant?: "primary" | "secondary"; size?: "md" | "sm" }) {
  const canUpload = useCan("training.edit");
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant={variant} size={size} icon={Upload} disabled={!canUpload} onClick={() => setOpen(true)}
        title={canUpload ? undefined : "Supervisors and Admins can upload recordings."}>Upload recordings</Button>
      {open && <UploadDialog onClose={() => setOpen(false)} onDone={onUploaded} />}
    </>
  );
}

// --- transcript + benchmark dialogs --------------------------------------------------------------------

function TranscriptDialog({ rec, onClose, onSaved }: { rec: RecordingT; onClose: () => void; onSaved: () => void }) {
  const [text, setText] = useState(rec.transcript ?? "");
  const [group, setGroup] = useState(rec.speaker_group ?? "");
  const action = useAction();
  const save = async (status: string) => {
    if (await action.run(() => api.patch(`/training/recordings/${rec.id}`, { transcript: text, speaker_group: group, transcription_status: status }))) { onSaved(); onClose(); }
  };
  return (
    <Dialog title={`Transcript for ${rec.id}`} onClose={onClose}
      footer={<><Button onClick={() => save(text ? "machine_draft" : "not_started")} disabled={action.pending}>Save as draft</Button>
        <Button variant="primary" onClick={() => save("human_reviewed")} disabled={action.pending || !text.trim()}>Save as reviewed</Button></>}>
      <audio controls preload="none" src={rec.audio_url} className="w-full">Your browser can't play this recording.</audio>
      <Field label="What the speaker said, word for word" help="Write it as spoken, mixing languages as the speaker did.">
        <textarea className="t-input" rows={5} value={text} onChange={(e) => setText(e.target.value)} lang={rec.language} />
      </Field>
      <Field label="Speaker group (optional)" help="For benchmark results by group, for example “female 18-35, Lusaka”. Leave blank if unknown.">
        <input className="t-input" value={group} onChange={(e) => setGroup(e.target.value)} />
      </Field>
      <FormError message={action.error} />
    </Dialog>
  );
}

function parseCsv(text: string): { language: string; speaker_group: string; reference: string; hypothesis: string }[] {
  const rows: string[][] = [];
  let cur: string[] = [], field = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") { cur.push(field); field = ""; }
    else if (ch === "\n" || ch === "\r") { if (ch === "\r" && text[i + 1] === "\n") i++; cur.push(field); rows.push(cur); cur = []; field = ""; }
    else field += ch;
  }
  if (field || cur.length) { cur.push(field); rows.push(cur); }
  const [head, ...body] = rows.filter((r) => r.some((c) => c.trim()));
  const idx = (n: string) => head?.findIndex((h) => h.trim().toLowerCase() === n) ?? -1;
  const [l, g, r, h] = ["language", "speaker_group", "reference", "hypothesis"].map(idx);
  if (l < 0 || r < 0 || h < 0) throw new Error("The CSV needs columns: language, speaker_group, reference, hypothesis.");
  return body.map((row) => ({ language: row[l].trim(), speaker_group: g >= 0 ? row[g].trim() || "all" : "all", reference: row[r], hypothesis: row[h] }));
}

function BenchmarkDialog({ datasets, onClose, onSaved }: { datasets: Dataset[]; onClose: () => void; onSaved: () => void }) {
  const [ds, setDs] = useState(datasets[0]?.id ?? "");
  const [model, setModel] = useState("");
  const [rows, setRows] = useState<ReturnType<typeof parseCsv> | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const action = useAction();
  const onFile = async (f: File) => {
    try { setRows(parseCsv(await f.text())); setParseError(null); } catch (e) { setRows(null); setParseError((e as Error).message); }
  };
  const save = async () => {
    if (!rows) return;
    if (await action.run(() => api.post("/training/benchmarks", { dataset_version_id: ds, model, rows }))) { onSaved(); onClose(); }
  };
  return (
    <Dialog title="Add benchmark results" onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" onClick={save} disabled={!rows || !model.trim() || !ds || action.pending}>{action.pending ? "Computing…" : "Compute and save"}</Button></>}>
      <p className="body-sm t-muted m-0">Upload a CSV of human reference transcripts and what the speech model heard. The server computes word error rate per language and speaker group.</p>
      <Field label="Dataset version">
        <select className="t-input" value={ds} onChange={(e) => setDs(e.target.value)}>{datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
      </Field>
      <Field label="Speech model" help="For example “Google chirp_2, en-ZA”.">
        <input className="t-input" value={model} onChange={(e) => setModel(e.target.value)} />
      </Field>
      <Field label="Results CSV" help="Columns: language, speaker_group, reference, hypothesis." error={parseError}>
        <input className="t-input" type="file" accept=".csv,text/csv" onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} style={{ paddingTop: 6 }} />
      </Field>
      {rows && <p className="body-sm m-0">{rows.length} utterances read.</p>}
      <FormError message={action.error} />
    </Dialog>
  );
}

// --- page ---------------------------------------------------------------------------------------------------

export default function DataTraining() {
  useDocumentTitle("Data and training");
  const summary = useApi<Summary>("/training/summary");
  const recs = useApi<{ items: RecordingT[] }>("/training/recordings");
  const datasets = useApi<{ items: Dataset[] }>("/training/datasets");
  const benches = useApi<{ items: Bench[] }>("/training/benchmarks");
  const canEdit = useCan("training.edit");
  const canDatasets = useCan("training.datasets");
  const [editing, setEditing] = useState<RecordingT | null>(null);
  const [benchOpen, setBenchOpen] = useState(false);
  const [uploaded, setUploaded] = useState<number | null>(null);
  const create = useAction();
  const reloadAll = () => { summary.reload(); recs.reload(); datasets.reload(); benches.reload(); };
  const onUploaded = (n: number) => { setUploaded(n); reloadAll(); };

  return (
    <>
      <PageHeader title="Data and training" description="Recordings, their transcripts, dataset versions and how well speech recognition works for each language and group of speakers." />
      <PolicyNotice />
      {uploaded !== null && <div className="mb-s5"><Banner tone="info" role="status">Uploaded {uploaded} {uploaded === 1 ? "recording" : "recordings"}. Transcribe them below to use them for training.</Banner></div>}

      <Load state={summary} what="the data summary" skeleton={<SkeletonRows rows={4} />}>
        {(s) => s.recordings === 0 ? (
          <EmptyState icon={FileAudio} title="No recordings yet"
            body="Start by uploading recordings collected with signed consent forms, or set up the phone line so calls are recorded."
            action={
              <div className="flex flex-wrap justify-center gap-s2">
                <UploadButton onUploaded={onUploaded} />
                <Link to="/settings?tab=phone" className="t-btn t-btn--secondary"><Phone className="t-icon" aria-hidden />Set up the recording line</Link>
                {!canEdit && <p className="caption t-muted w-full text-center m-0 mt-s1">Supervisors and Admins can upload recordings.</p>}
              </div>
            } />
        ) : (
          <>
            <div className="grid gap-s4 grid-cols-2 lg:grid-cols-4 mb-s5">
              <StatTile label="Recordings" value={s.recordings} meta={s.minutes >= 1 ? `${s.minutes} minutes of measured audio` : "Under a minute of measured audio"} />
              <StatTile label="Transcripts reviewed" value={s.by_transcription.human_reviewed ?? 0} meta={`${s.by_transcription.machine_draft ?? 0} drafts, ${s.by_transcription.not_started ?? 0} not started`} />
              <StatTile label="Ready for training" value={s.usable} meta="With consent and a reviewed transcript" />
              <StatTile label="Dataset versions" value={s.datasets} meta={`${s.benchmarks} benchmark results`} />
            </div>

            <div className="t-stack" style={{ gap: "var(--space-5)" }}>
              <Card title="Recordings" id="recs" pad={false} actions={<UploadButton onUploaded={onUploaded} variant="secondary" size="sm" />}>
                <div className="px-s5 pb-s5">
                  <Load state={recs} what="recordings">
                    {(d) => (
                      <div className="t-table-wrap">
                        <table className="t-table t-table--compact">
                          <thead><tr><th scope="col">Recording</th><th scope="col">Source</th><th scope="col">Language</th><th scope="col" className="t-num">Length</th><th scope="col">Consent</th><th scope="col">Transcript</th><th scope="col">Speaker group</th><th scope="col">Deleted on</th><th scope="col"><span className="t-sr">Actions</span></th></tr></thead>
                          <tbody>
                            {d.items.map((r) => {
                              const [tone, word] = TRANSCRIPTION[r.transcription_status];
                              return (
                                <tr key={r.id}>
                                  <td className="t-id">{r.id}</td>
                                  <td>{r.source === "call" && r.call_id
                                    ? <span className="body-sm">Call <Link className="mono" to={`/calls/${r.call_id}`}>{r.call_id}</Link></span>
                                    : <span className="body-sm">Upload<div className="t-cell-sub truncate max-w-[200px]" title={r.filename ?? ""}>{r.filename}</div></span>}</td>
                                  <td>{langLabel(r.language)}</td>
                                  <td className="t-num">{r.duration_ms !== null ? `${Math.round(r.duration_ms / 1000)}s` : "—"}</td>
                                  <td>{r.consent === "declined" ? <StatusChip status="denied" label="Declined" />
                                    : r.consent === "consent_form" ? <Chip tone="outline">Form <span className="mono">{r.consent_form}</span></Chip>
                                    : <Chip tone="outline">Notice given</Chip>}</td>
                                  <td><Chip tone={tone}>{word}</Chip></td>
                                  <td>{r.speaker_group ?? <span className="t-muted">Unknown</span>}</td>
                                  <td className="whitespace-nowrap">{calendarDay(r.delete_after.slice(0, 10))}</td>
                                  <td>{canEdit && r.consent !== "declined" && <Button size="sm" icon={PenLine} onClick={() => setEditing(r)}>Transcribe</Button>}</td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </Load>
                </div>
              </Card>

              <div className="grid gap-s5 lg:grid-cols-2">
                <Card title="Dataset versions" id="datasets" actions={canDatasets ? <Button size="sm" icon={Plus} disabled={create.pending || s.usable === 0}
                  title={s.usable === 0 ? "Review at least one transcript first." : undefined}
                  onClick={async () => { if (await create.run(() => api.post("/training/datasets", {}))) reloadAll(); }}>{create.pending ? "Creating…" : "New version"}</Button> : undefined}>
                  <FormError message={create.error} />
                  <Load state={datasets} what="dataset versions">
                    {(d) => d.items.length === 0 ? (
                      <p className="body-sm t-muted m-0 flex items-start gap-s2"><Layers className="t-icon mt-[2px]" aria-hidden />
                        {s.usable === 0 ? "Not set up yet: a version needs at least one recording with a reviewed transcript." : "No versions yet. A version is a frozen set of ready recordings."}</p>
                    ) : (
                      <ul className="t-stack m-0 p-0 list-none">
                        {d.items.map((v) => (
                          <li key={v.id} className="flex flex-wrap items-center gap-s2 body-sm">
                            <span className="mono">{v.name}</span>
                            <span>{v.size} recordings</span>
                            <span className="t-muted">{Object.entries(v.counts).map(([l, n]) => `${langLabel(l)} ${n}`).join(", ")}</span>
                            <span className="caption t-muted ml-auto">{v.created_by} · {dateTime(v.created_at)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </Load>
                </Card>

                <Card title="Benchmarks: word error rate" id="bench" actions={canDatasets && (datasets.data?.items.length ?? 0) > 0 ? <Button size="sm" icon={Upload} onClick={() => setBenchOpen(true)}>Add results</Button> : undefined}>
                  <Load state={benches} what="benchmark results">
                    {(d) => d.items.length === 0 ? (
                      <p className="body-sm t-muted m-0 flex items-start gap-s2"><BarChart3 className="t-icon mt-[2px]" aria-hidden />
                        No results yet. They appear after a speech model is tested on a dataset version. Lower is better.</p>
                    ) : (
                      <div className="t-table-wrap">
                        <table className="t-table">
                          <thead><tr><th scope="col">Model</th><th scope="col">Dataset</th><th scope="col">Language</th><th scope="col">Speaker group</th><th scope="col" className="t-num">WER</th><th scope="col" className="t-num">Utterances</th></tr></thead>
                          <tbody>
                            {d.items.map((b) => (
                              <tr key={b.id}>
                                <td>{b.model}</td><td className="t-id">{b.dataset ?? "—"}</td><td>{langLabel(b.language)}</td><td>{b.speaker_group}</td>
                                <td className="t-num"><span className="inline-flex items-center gap-s2 justify-end">
                                  <span className="t-bar-track w-[60px]" aria-hidden><span className="t-bar-fill block" style={{ width: `${Math.min(100, b.wer * 100)}%` }} /></span>
                                  {(b.wer * 100).toFixed(1)}%</span></td>
                                <td className="t-num">{b.utterances}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </Load>
                </Card>
              </div>
              {!canEdit && <p className="caption t-muted flex items-center gap-s1"><Database className="t-icon" aria-hidden />Supervisors and Admins can upload and transcribe recordings; Admins create dataset versions and add benchmark results.</p>}
            </div>
          </>
        )}
      </Load>
      {editing && <TranscriptDialog rec={editing} onClose={() => setEditing(null)} onSaved={reloadAll} />}
      {benchOpen && datasets.data && <BenchmarkDialog datasets={datasets.data.items} onClose={() => setBenchOpen(false)} onSaved={reloadAll} />}
    </>
  );
}
