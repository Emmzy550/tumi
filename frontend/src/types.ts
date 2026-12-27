// Shapes returned by the Tumi API (see backend/tumi/serialize.py).

export type Role = "admin" | "supervisor" | "agent" | "viewer";
export type Mode = "mock" | "live";
export type Lang = "ny" | "en" | "bem" | "toi" | "loz";

export interface Me {
  user: { id: string; email: string; name: string; role: Role; role_label: string };
  permissions: string[];
  company: { id: string; name: string };
  mode: Mode;
  preferences: { data_policy_notice_dismissed: boolean };
}

export type CallStatus = "active" | "waiting_for_staff" | "with_staff" | "ended";
export type Outcome = "resolved" | "handed_over" | "handled_by_staff" | "dropped" | "no_action";

export interface CallSummary {
  id: string;
  channel: "simulator" | "phone";
  is_mock: boolean;
  status: CallStatus;
  step: string;
  language: Lang;
  caller_ref: string | null;
  account_no: string | null;
  started_at: string;
  ended_at: string | null;
  outcome: Outcome | null;
  end_reason: string | null;
  handover_reason: string | null;
  handover_summary: string | null;
  handover_at: string | null;
  taken_over_by: string | null;
  taken_over_by_name: string | null;
  taken_over_at: string | null;
  misunderstandings: number;
  turn_count: number;
}

export interface TurnT {
  id: number;
  seq: number;
  speaker: "agent" | "caller" | "staff";
  lang: Lang;
  text: string;
  gloss: string | null;
  confidence: number | null;
  typed: boolean;
  line_key: string | null;
  review_status: "draft" | "reviewed" | "recorded" | null;
  step: string | null;
  staff_name: string | null;
  at: string;
}

export interface AuditT {
  id: number;
  at: string;
  kind: string;
  actor_type: "agent" | "user" | "system";
  actor_name: string;
  call_id: string | null;
  op: string;
  allowed: boolean | null;
  summary: string;
  details: Record<string, unknown>;
}

export interface PromiseT {
  id: string;
  call_id: string | null;
  account_no: string;
  amount: number;
  due_date: string;
  crm_ref: string;
  status: "upcoming" | "kept" | "missed";
  status_evidence: {
    statement_through: string;
    paid_total: number;
    payments: { ref: string; amount: number; provider: string; paid_on: string }[];
  } | null;
  status_set_at: string | null;
  is_mock: boolean;
  created_at: string;
}

export interface TicketT {
  id: string;
  call_id: string | null;
  kind: "fault" | "payment_check";
  account_no: string | null;
  summary: string;
  crm_ref: string | null;
  status: "open" | "in_progress" | "resolved";
  owner_id: string | null;
  owner_name: string | null;
  is_mock: boolean;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  resolved_by: string | null;
}

export interface RecordingT {
  id: string;
  source: "call" | "upload";
  call_id: string | null;
  filename: string | null;
  duration_ms: number | null;
  language: Lang;
  consent: "notice_given" | "declined" | "consent_form";
  consent_form: string | null;
  audio_url: string;
  uploaded_by?: string;
  transcription_status: "not_started" | "machine_draft" | "human_reviewed";
  transcript: string | null;
  speaker_group: string | null;
  created_at: string;
  delete_after: string;
}

export interface CallDetailT {
  call: CallSummary;
  turns: TurnT[];
  gateway: AuditT[];
  events: AuditT[];
  promises: PromiseT[];
  tickets: TicketT[];
  recording: RecordingT | null;
  steps: Record<string, string>;
}

export interface TodayT {
  date: string;
  total_calls_ever: number;
  calls_handled: number;
  calls_ended: number;
  resolved_without_staff: number;
  handovers: number;
  promises_recorded: number;
  tickets_opened: number;
  by_language: { language: Lang; label: string; calls: number }[];
  by_hour: { hour: number; calls: number }[];
  includes_mock: boolean;
  waiting_now: number;
  active_now: number;
  recent: CallSummary[];
}

export interface Integration {
  id: "twilio" | "google" | "crm";
  name: string;
  purpose: string;
  status: "connected" | "not_connected" | "error" | "mock";
  detail?: string;
  message?: string;
  steps?: string[];
  webhook?: string;
  checked_at: string;
}

export interface LineLangState {
  text: string | null;
  default_text: string | null;
  edited: boolean;
  status: "draft" | "reviewed" | "recorded" | null;
  has_recording?: boolean;
  recording_by?: string | null;
  reviewed_by?: string | null;
  updated_by?: string | null;
  updated_at?: string | null;
}

export interface LineT {
  key: string;
  step: string;
  step_label: string;
  note: string;
  placeholders: string[];
  en: string;
  langs: Record<"ny" | "bem" | "toi" | "loz", LineLangState>;
}

export interface MockAccount {
  account_no: string;
  name: string;
  phone: string;
  balance: number;
  paid_until: string;
  paid_up: boolean;
  product: string;
  pending_payments: number;
}

export type LiveEvent =
  | { type: "hello"; mode: Mode }
  | { type: "ping" }
  | { type: "reconnected" }
  | { type: "call.started"; call: CallSummary }
  | { type: "call.updated"; call: CallSummary }
  | { type: "call.turn"; call_id: string; turn: TurnT }
  | { type: "call.gateway"; call_id: string; decision: AuditT }
  | { type: "promise.created"; promise: PromiseT }
  | { type: "promises.changed" }
  | { type: "ticket.created"; ticket: TicketT }
  | { type: "ticket.updated"; ticket: TicketT };
