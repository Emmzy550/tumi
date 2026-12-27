import type { CallStatus, Lang, Outcome } from "./types";

const TZ = "Africa/Lusaka";

const timeFmt = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit", second: "2-digit" });
const shortTimeFmt = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
const dateFmt = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, day: "numeric", month: "short", year: "numeric" });
const dayFmt = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "short", day: "numeric", month: "short" });
const longDayFmt = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "long", day: "numeric", month: "long" });

export const time = (iso: string | null | undefined) => (iso ? timeFmt.format(new Date(iso)) : "—");
export const shortTime = (iso: string | null | undefined) => (iso ? shortTimeFmt.format(new Date(iso)) : "—");
export const date = (iso: string | null | undefined) => (iso ? dateFmt.format(new Date(iso)) : "—");
export const longDay = (iso: string) => longDayFmt.format(new Date(iso));

/** A calendar date (YYYY-MM-DD) shown without time-zone shifting. */
export function calendarDay(ymd: string): string {
  const [y, m, d] = ymd.split("-").map(Number);
  return dayFmt.format(new Date(Date.UTC(y, m - 1, d, 12)));
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const today = dateFmt.format(new Date());
  return dateFmt.format(d) === today ? `Today ${shortTimeFmt.format(d)}` : `${dateFmt.format(d)} ${shortTimeFmt.format(d)}`;
}

export function duration(startIso: string, endIso?: string | null, now = Date.now()): string {
  const ms = Math.max(0, (endIso ? new Date(endIso).getTime() : now) - new Date(startIso).getTime());
  const s = Math.round(ms / 1000);
  const m = Math.floor(s / 60);
  return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}:${String(s % 60).padStart(2, "0")}`;
}

export const kwacha = (n: number) => `K${n.toLocaleString("en-GB", { maximumFractionDigits: 2 })}`;

export const LANG_LABEL: Record<Lang, string> = { ny: "Nyanja", en: "English", bem: "Bemba", toi: "Tonga", loz: "Lozi" };
export const langLabel = (l: string) => LANG_LABEL[l as Lang] ?? l;

export const STATUS_LABEL: Record<CallStatus, string> = {
  active: "With Tumi",
  waiting_for_staff: "Waiting for staff",
  with_staff: "With staff",
  ended: "Ended",
};

export const OUTCOME_LABEL: Record<Outcome, string> = {
  resolved: "Resolved",
  handed_over: "Handed over",
  handled_by_staff: "Handled by staff",
  dropped: "Dropped",
  no_action: "No action needed",
};

export const percent = (n: number, d: number) => (d === 0 ? null : Math.round((n / d) * 100));
