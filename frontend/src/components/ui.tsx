// Tumi component library: thin React wrappers over the design system's
// classes (components/bundle.css). Every colour, radius and font is a token.

import {
  AlertTriangle, Check, CircleSlash, Clock, Headset, Lock, Mic, PenLine, X, type LucideIcon,
} from "lucide-react";
import {
  cloneElement, isValidElement, useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactElement, type ReactNode,
} from "react";
import { ApiError } from "../api";
import type { Loadable } from "../hooks";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

// --- Button ----------------------------------------------------------------------------

type Variant = "primary" | "accent" | "secondary" | "ghost";
interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: "md" | "sm";
  icon?: LucideIcon;
}

export function Button({ variant = "secondary", size = "md", icon: Icon, className, children, type = "button", ...rest }: ButtonProps) {
  return (
    <button type={type} className={cx("t-btn", `t-btn--${variant}`, size === "sm" && "t-btn--sm", className)} {...rest}>
      {Icon && <Icon className="t-icon" aria-hidden />}
      {children}
    </button>
  );
}

// --- Chips -------------------------------------------------------------------------------

type Tone = "success" | "warning" | "danger" | "primary" | "outline" | "neutral";

export function Chip({ tone = "neutral", icon: Icon, children, title, className }: {
  tone?: Tone; icon?: LucideIcon; children: ReactNode; title?: string; className?: string;
}) {
  return (
    <span className={cx("t-chip", tone !== "neutral" && `t-chip--${tone}`, className)} title={title}>
      {Icon && <Icon className="t-icon" aria-hidden />}
      {children}
    </span>
  );
}

const STATUS: Record<string, [Tone, LucideIcon | undefined, string]> = {
  kept: ["success", Check, "Kept"],
  allowed: ["success", Check, "Allowed"],
  resolved: ["success", Check, "Resolved"],
  recorded: ["success", Mic, "Recorded"],
  connected: ["success", Check, "Connected"],
  upcoming: ["warning", Clock, "Upcoming"],
  draft: ["warning", PenLine, "Draft"],
  promise_recorded: ["warning", Clock, "Promise recorded"],
  open: ["warning", Clock, "Open"],
  in_progress: ["primary", Clock, "In progress"],
  missed: ["danger", X, "Missed"],
  denied: ["danger", X, "Denied"],
  dropped: ["danger", X, "Dropped"],
  not_connected: ["danger", CircleSlash, "Not connected"],
  error: ["danger", AlertTriangle, "Error"],
  handed_over: ["primary", Headset, "Handed over"],
  with_staff: ["primary", Headset, "With staff"],
  waiting_for_staff: ["warning", Headset, "Waiting for staff"],
  handled_by_staff: ["primary", Headset, "Handled by staff"],
  reviewed: ["primary", Check, "Reviewed"],
  no_action: ["outline", undefined, "No action needed"],
  closed: ["outline", undefined, "Closed"],
  ended: ["outline", undefined, "Ended"],
  mock: ["warning", undefined, "Mock"],
  active: ["primary", undefined, "With Tumi"],
};

/** A status in a word, with colour and an icon. Never colour alone. */
export function StatusChip({ status, label }: { status: string; label?: string }) {
  const [tone, icon, word] = STATUS[status] ?? ["outline", undefined, status.replace(/_/g, " ")];
  return <Chip tone={tone} icon={icon}>{label ?? word}</Chip>;
}

/** Speech confidence for one caller turn: "Heard 94%". */
export function ConfidenceChip({ value, typed }: { value: number | null; typed?: boolean }) {
  if (typed || value === null) return <Chip tone="outline">Typed (simulator)</Chip>;
  const pct = Math.round(value * 100);
  const tone: Tone = pct >= 85 ? "success" : pct >= 60 ? "warning" : "danger";
  const icon = pct >= 85 ? Check : pct >= 60 ? AlertTriangle : X;
  return <Chip tone={tone} icon={icon} title="Speech recognition confidence">Heard {pct}%</Chip>;
}

/** Mock / Live / Disconnected, as reported by the server. */
export function EnvBadge({ mode, disconnected }: { mode: "mock" | "live"; disconnected?: boolean }) {
  const tone = disconnected ? "danger" : mode === "live" ? "success" : "warning";
  const word = disconnected ? "Disconnected" : mode === "live" ? "Live" : "Mock";
  return (
    <span className={`t-chip t-chip--${tone} t-env`} role="status" aria-label={`Environment: ${word}`}>
      <span className="t-chip__dot" aria-hidden />
      {word}
    </span>
  );
}

export function DraftChip() {
  return <Chip tone="warning" icon={PenLine} title="Needs native-speaker review">Draft line</Chip>;
}

export function MockTag() {
  return <Chip tone="warning" title="Made with the mock company system">Mock data</Chip>;
}

// --- Layout pieces ----------------------------------------------------------------------

export function PageHeader({ title, description, actions, meta }: {
  title: string; description?: ReactNode; actions?: ReactNode; meta?: ReactNode;
}) {
  return (
    <div className="t-page-head">
      <div className="min-w-0">
        <h1 className="title">{title}</h1>
        {description && <p>{description}</p>}
        {meta && <div className="mt-s2 t-row">{meta}</div>}
      </div>
      {actions && <div className="t-row">{actions}</div>}
    </div>
  );
}

export function Card({ title, actions, children, className, pad = true, id }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean; id?: string;
}) {
  return (
    <section className={cx("t-card", !pad && "!p-0", className)} aria-labelledby={title && id ? `${id}-h` : undefined}>
      {(title || actions) && (
        <div className={cx("flex flex-wrap items-center justify-between gap-s2", pad ? "mb-s4" : "px-s5 pt-s5 pb-s4")}>
          {title && <h2 className="heading" id={id ? `${id}-h` : undefined}>{title}</h2>}
          {actions && <div className="t-row">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function StatTile({ label, value, meta }: { label: string; value: number | string | null; meta: ReactNode }) {
  const empty = value === null;
  return (
    <div className="t-card">
      <div className="t-stat__label">{label}</div>
      <div className={cx("t-stat__value", empty && "t-muted")}>{empty ? "—" : value}</div>
      <div className="t-stat__meta">{empty ? "None recorded yet" : meta}</div>
    </div>
  );
}

export function Banner({ tone = "info", icon: Icon = AlertTriangle, children, role }: {
  tone?: "info" | "warning" | "danger"; icon?: LucideIcon; children: ReactNode; role?: string;
}) {
  return (
    <div className={`t-banner t-banner--${tone}`} role={role}>
      <Icon className="t-icon" aria-hidden />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

// --- States ---------------------------------------------------------------------------------

export function EmptyState({ icon: Icon, title, body, action, variant = "empty" }: {
  icon: LucideIcon; title: string; body: ReactNode; action?: ReactNode; variant?: "empty" | "error";
}) {
  return (
    <div className={cx("t-empty", variant === "error" && "t-empty--error")} role={variant === "error" ? "alert" : undefined}>
      <div className="t-empty__icon"><Icon className="t-icon" aria-hidden /></div>
      <div className="t-empty__title">{title}</div>
      <div className="t-empty__body">{body}</div>
      {action && <div style={{ marginTop: "var(--space-2)" }}>{action}</div>}
    </div>
  );
}

/** Permission denied: names the roles that do have access. */
export function DeniedState({ roles }: { roles: string[] }) {
  return (
    <EmptyState icon={Lock} title="You don't have access"
      body={`This needs the ${joinRoles(roles)} role. Ask an Admin if you need it.`} />
  );
}

export function ErrorState({ error, what, onRetry }: { error: ApiError; what: string; onRetry?: () => void }) {
  if (error.status === 403) return <DeniedState roles={error.roles} />;
  return (
    <EmptyState variant="error" icon={AlertTriangle} title={`Couldn't load ${what}`}
      body={error.status === 0 ? "The server didn't respond. Nothing has been changed. Check your connection and try again." : error.message}
      action={onRetry && <Button size="sm" onClick={onRetry}>Retry</Button>} />
  );
}

export function joinRoles(roles: string[]): string {
  if (roles.length === 0) return "right";
  if (roles.length === 1) return roles[0];
  return `${roles.slice(0, -1).join(", ")} or ${roles[roles.length - 1]}`;
}

export function Skeleton({ h = 16, w = "100%", className }: { h?: number; w?: number | string; className?: string }) {
  return <div className={cx("t-skel", className)} style={{ height: h, width: w }} aria-hidden />;
}

export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="t-card t-stack" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} h={20} w={`${92 - (i % 3) * 14}%`} />)}
    </div>
  );
}

/** Render loading skeleton, error state, or the content of a Loadable. */
export function Load<T>({ state, what, children, skeleton }: {
  state: Loadable<T>; what: string; children: (data: T) => ReactNode; skeleton?: ReactNode;
}) {
  if (state.data === null && state.error) return <ErrorState error={state.error} what={what} onRetry={state.reload} />;
  if (state.data === null) return <>{skeleton ?? <SkeletonRows />}</>;
  return (
    <>
      {state.error && state.error.status !== 403 && (
        <div className="mb-s4">
          <Banner tone="danger" role="alert">Couldn't refresh {what}. Showing what was loaded earlier. {state.error.message}</Banner>
        </div>
      )}
      {children(state.data)}
    </>
  );
}

// --- Forms ----------------------------------------------------------------------------------

export function Field({ label, help, error, children, className }: {
  label: ReactNode; help?: ReactNode; error?: string | null; children: ReactElement; className?: string;
}) {
  const id = useId();
  const helpId = `${id}-help`;
  const control = isValidElement(children)
    ? cloneElement(children as ReactElement<Record<string, unknown>>, {
        id,
        "aria-invalid": error ? true : undefined,
        "aria-describedby": help || error ? helpId : undefined,
      })
    : children;
  return (
    <div className={cx("t-field", error && "t-field--error", className)}>
      <label htmlFor={id}>{label}</label>
      {control}
      {(error || help) && <span className="t-field__help" id={helpId}>{error || help}</span>}
    </div>
  );
}

export function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return <Banner tone="danger" role="alert">{message}</Banner>;
}

export function Segmented<T extends string>({ value, onChange, options, label }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string; count?: number }[]; label: string;
}) {
  return (
    <div className="t-seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)}>
          {o.label}{o.count !== undefined && <span className="mono ml-1">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

// --- Dialog ---------------------------------------------------------------------------------

export function Dialog({ title, onClose, children, footer }: {
  title: string; onClose: () => void; children: ReactNode; footer?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const node = ref.current;
    const focusables = () =>
      Array.from(node?.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])') ?? []);
    (focusables()[0] ?? node)?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "Tab") {
        const f = focusables();
        if (f.length === 0) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      prev?.focus();
    };
  }, [onClose]);
  return (
    <>
      <div className="t-scrim" onClick={onClose} aria-hidden />
      <div className="t-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={ref} tabIndex={-1}>
        <div className="flex items-start justify-between gap-s3 mb-s4">
          <h2 className="heading" id={titleId}>{title}</h2>
          <button type="button" className="t-btn t-btn--ghost t-btn--sm" onClick={onClose} aria-label="Close">
            <X className="t-icon" aria-hidden />
          </button>
        </div>
        <div className="t-stack">{children}</div>
        {footer && <div className="t-row justify-end mt-s5">{footer}</div>}
      </div>
    </>
  );
}

export { cx };
