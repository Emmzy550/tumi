import { Eye, EyeOff, LogIn } from "lucide-react";
import { useEffect, useId, useState, type FormEvent, type InputHTMLAttributes } from "react";
import { api } from "../api";
import { Wordmark } from "../components/Logo";
import SigninShowcase from "../components/SigninShowcase";
import { Button, EnvBadge, Field, FormError } from "../components/ui";
import { useAction, useDocumentTitle } from "../hooks";

/** Mode and version come from the public health check; nothing secret is exposed. */
function LoginFooter() {
  const [info, setInfo] = useState<{ mode: "mock" | "live"; version: string } | null>(null);
  useEffect(() => {
    let alive = true;
    fetch("/api/health").then((r) => (r.ok ? r.json() : null)).then((d) => { if (alive && d) setInfo(d); }).catch(() => {});
    return () => { alive = false; };
  }, []);
  return (
    <footer className="t-login__footer">
      {info?.mode === "mock" && <EnvBadge mode="mock" />}
      {info?.version && <span className="mono">Tumi v{info.version}</span>}
      <span>Need help? Ask your company's Admin.</span>
    </footer>
  );
}

/** Password input with a show/hide button. Field passes id and aria props through to the input. */
function PasswordInput({ shown, onToggle, ...input }: InputHTMLAttributes<HTMLInputElement> & { shown: boolean; onToggle: () => void }) {
  return (
    <div className="t-password">
      <input {...input} type={shown ? "text" : "password"} className="t-input" />
      <button type="button" className="t-password__toggle" onClick={onToggle}
        aria-label={shown ? "Hide password" : "Show password"} aria-controls={input.id} aria-pressed={shown}>
        {shown ? <EyeOff className="t-icon" aria-hidden /> : <Eye className="t-icon" aria-hidden />}
      </button>
    </div>
  );
}

export default function Login({ onSignedIn, reason }: { onSignedIn: () => void; reason?: string }) {
  useDocumentTitle("Sign in");
  // The fields are deliberately uncontrolled: the browser owns their values, so a
  // re-render (e.g. the eye button) can never wipe what autofill put in them.
  const [showPassword, setShowPassword] = useState(false);
  const [forgotOpen, setForgotOpen] = useState(false);
  const forgotId = useId();
  const { pending, error, setError, run } = useAction();

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    // Read what is actually in the fields: browser autofill doesn't fire change events.
    const form = new FormData(e.currentTarget);
    const typedEmail = String(form.get("email") ?? "").trim();
    const typedPassword = String(form.get("password") ?? "");
    if (!typedEmail || !typedPassword) {
      setError("Enter your email and password.");
      return;
    }
    const ok = await run(() => api.post("/auth/login", { email: typedEmail, password: typedPassword }));
    if (ok) onSignedIn();
  };

  return (
    <div className="t-login">
      <div className="t-login__form">
        <div className="t-login__main">
        <form onSubmit={submit} className="w-full max-w-[380px] t-stack" style={{ gap: "var(--space-4)" }} noValidate>
          <Wordmark size={34} className="t-brand--lg" />
          <div className="t-login__heading">
            <h1 className="title">Sign in</h1>
            <p className="body-sm t-muted mt-s1">Use the account your company's Admin gave you.</p>
          </div>
          {reason && <div className="t-banner t-banner--info" role="status">{reason}</div>}
          <FormError message={error} />
          <Field label="Email">
            <input className="t-input" type="email" name="email" autoComplete="username" required />
          </Field>
          <Field label="Password">
            <PasswordInput name="password" autoComplete="current-password" required
              shown={showPassword} onToggle={() => setShowPassword((s) => !s)} />
          </Field>
          <Button variant="primary" type="submit" icon={LogIn} disabled={pending} aria-busy={pending} className="justify-center">
            {pending ? "Signing in…" : "Sign in"}
          </Button>
          <div>
            <button type="button" className="t-link body-sm" aria-expanded={forgotOpen} aria-controls={forgotId}
              onClick={() => setForgotOpen((o) => !o)}>
              Forgot password?
            </button>
            <div id={forgotId} hidden={!forgotOpen} className="body-sm t-muted mt-s2" role="status">
              Ask your company's Admin to reset it. Admins can reset passwords from Settings › Team.
            </div>
          </div>
          <p className="caption t-muted">Recordings are used only to run and improve the service. They are never sold.</p>
        </form>
        </div>
        <LoginFooter />
      </div>
      <SigninShowcase />
    </div>
  );
}
