import {
  AlertTriangle, Clock, Database, FlaskConical, Headset, Home, ListOrdered, LogOut, Menu, MessagesSquare, Monitor,
  Moon, PhoneCall, Search, Settings, SlidersHorizontal, Sun, Ticket, WifiOff,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { api, qs } from "../api";
import { useMe } from "../hooks";
import { useLive, useLiveEvents } from "../live";
import { useTheme, type ThemePref } from "../theme";
import { Wordmark } from "./Logo";
import { EnvBadge, StatusChip } from "./ui";

interface NavItem { to: string; label: string; icon: typeof Home; count?: number }

function useHandoverCount(): number {
  const [count, setCount] = useState(0);
  const timer = useRef<number>();
  const refresh = useCallback(() => {
    api.get<{ items: unknown[] }>("/handovers").then((d) => setCount(d.items.filter((c) => (c as { status: string }).status === "waiting_for_staff").length)).catch(() => {});
  }, []);
  useEffect(refresh, [refresh]);
  useLiveEvents((e) => {
    if (e.type === "call.updated" || e.type === "call.started" || e.type === "reconnected") {
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(refresh, 250);
    }
  });
  return count;
}

function Sidebar({ waiting, onNavigate }: { waiting: number; onNavigate?: () => void }) {
  const groups: { label: string; items: NavItem[] }[] = [
    {
      label: "Operations",
      items: [
        { to: "/", label: "Today", icon: Home },
        { to: "/live", label: "Live calls", icon: PhoneCall },
        { to: "/calls", label: "Call history", icon: ListOrdered },
        { to: "/handovers", label: "Handover queue", icon: Headset, count: waiting },
        { to: "/promises", label: "Promises", icon: Clock },
        { to: "/tickets", label: "Tickets", icon: Ticket },
      ],
    },
    {
      label: "Agent",
      items: [
        { to: "/conversation", label: "Conversation", icon: MessagesSquare },
        { to: "/rules", label: "Rules", icon: SlidersHorizontal },
        { to: "/simulator", label: "Simulator", icon: FlaskConical },
      ],
    },
    {
      label: "Company",
      items: [
        { to: "/training", label: "Data and training", icon: Database },
        { to: "/settings", label: "Settings", icon: Settings },
      ],
    },
  ];
  return (
    <nav className="t-sidebar" aria-label="Main">
      <Wordmark />
      {groups.map((g) => (
        <div key={g.label} className="flex flex-col gap-[2px]">
          <div className="t-nav-group" aria-hidden>{g.label}</div>
          {g.items.map(({ to, label, icon: Icon, count }) => (
            <NavLink key={to} to={to} end={to === "/"} className="t-nav" onClick={onNavigate}>
              <Icon className="t-icon" aria-hidden />
              {label}
              {count ? <span className="t-nav__count" aria-label={`${count} waiting`}>{count}</span> : null}
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  );
}

interface SearchResults {
  calls: { id: string; account_no: string | null; status: string }[];
  promises: { id: string; account_no: string; status: string }[];
  tickets: { id: string; account_no: string | null; kind: string; status: string }[];
}

function GlobalSearch() {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [res, setRes] = useState<SearchResults | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (q.trim().length < 2) { setRes(null); return; }
    const t = window.setTimeout(() => {
      api.get<SearchResults>(`/search${qs({ q })}`).then((r) => { setRes(r); setActive(0); }).catch(() => setRes(null));
    }, 200);
    return () => window.clearTimeout(t);
  }, [q]);

  const items = res ? [
    ...res.calls.map((c) => ({ id: c.id, sub: c.account_no ? `Account ${c.account_no}` : "Call", status: c.status, to: `/calls/${c.id}` })),
    ...res.promises.map((p) => ({ id: p.id, sub: `Promise · account ${p.account_no}`, status: p.status, to: `/promises?focus=${p.id}` })),
    ...res.tickets.map((t) => ({ id: t.id, sub: `${t.kind === "fault" ? "Fault" : "Payment check"}${t.account_no ? ` · account ${t.account_no}` : ""}`, status: t.status, to: `/tickets?focus=${t.id}` })),
  ] : [];

  const go = (to: string) => { setOpen(false); setQ(""); navigate(to); };

  return (
    <div className="relative flex-1 max-w-[360px] ml-auto t-hide-narrow">
      <label className="t-search" style={{ maxWidth: "none" }}>
        <Search className="t-icon" aria-hidden />
        <span className="t-sr">Search calls, accounts, tickets</span>
        <input
          ref={inputRef}
          value={q}
          role="combobox"
          aria-expanded={open && items.length > 0}
          aria-controls="t-search-results"
          aria-autocomplete="list"
          aria-activedescendant={open && items[active] ? `sr-${items[active].id}` : undefined}
          placeholder="Search calls, accounts, tickets"
          onChange={(e) => { setQ(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, items.length - 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
            else if (e.key === "Enter" && items[active]) go(items[active].to);
            else if (e.key === "Escape") { setOpen(false); inputRef.current?.blur(); }
          }}
        />
        <span className="t-kbd" aria-hidden>/</span>
      </label>
      {open && q.trim().length >= 2 && res && (
        <div className="t-menu" style={{ left: 0, right: 0 }}>
          {items.length === 0 ? (
            <div className="t-menu__label">No calls, promises or tickets match “{q}”.</div>
          ) : (
            <ul id="t-search-results" role="listbox" aria-label="Search results" className="m-0 p-0 list-none">
              {items.map((it, i) => (
                <li key={it.id} id={`sr-${it.id}`} role="option" aria-selected={i === active}>
                  <button type="button" className="t-menu__item" style={i === active ? { background: "var(--surface-sunken)" } : undefined}
                    onMouseDown={(e) => e.preventDefault()} onClick={() => go(it.to)}>
                    <span className="mono">{it.id}</span>
                    <span className="t-muted caption truncate">{it.sub}</span>
                    <span className="ml-auto"><StatusChip status={it.status} /></span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function UserMenu({ onSignOut }: { onSignOut: () => void }) {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const [theme, setTheme] = useTheme();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDoc); document.removeEventListener("keydown", onKey); };
  }, [open]);
  const initials = me.user.name.split(/\s+/).map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  const themes: { v: ThemePref; label: string; icon: typeof Sun }[] = [
    { v: "system", label: "System", icon: Monitor }, { v: "light", label: "Light", icon: Sun }, { v: "dark", label: "Dark", icon: Moon },
  ];
  return (
    <div className="relative" ref={ref}>
      <button type="button" className="t-avatar border-0 cursor-pointer" aria-haspopup="menu" aria-expanded={open}
        aria-label={`Account menu for ${me.user.name}`} onClick={() => setOpen((o) => !o)}>
        {initials}
      </button>
      {open && (
        <div className="t-menu" role="menu">
          <div className="px-s3 py-s2">
            <div className="label">{me.user.name}</div>
            <div className="caption t-muted">{me.user.email}</div>
            <div className="caption t-muted">{me.user.role_label} · {me.company.name}</div>
          </div>
          <hr />
          <div className="t-menu__label" id="theme-label">Theme</div>
          <div role="group" aria-labelledby="theme-label">
            {themes.map(({ v, label, icon: Icon }) => (
              <button key={v} type="button" role="menuitemradio" aria-checked={theme === v} className="t-menu__item" onClick={() => setTheme(v)}>
                <Icon className="t-icon" aria-hidden />{label}{theme === v && <span className="ml-auto caption t-muted">Selected</span>}
              </button>
            ))}
          </div>
          <hr />
          <button type="button" role="menuitem" className="t-menu__item" onClick={onSignOut}>
            <LogOut className="t-icon" aria-hidden />Sign out
          </button>
        </div>
      )}
    </div>
  );
}

export function AppShell({ children, onSignOut }: { children: ReactNode; onSignOut: () => void }) {
  const me = useMe();
  const { status } = useLive();
  const waiting = useHandoverCount();
  const [drawer, setDrawer] = useState(false);
  const location = useLocation();
  const menuBtn = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);

  useEffect(() => setDrawer(false), [location.pathname]);
  useEffect(() => {
    if (!drawer) return;
    const node = drawerRef.current;
    node?.querySelector<HTMLElement>("a,button")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setDrawer(false); menuBtn.current?.focus(); }
      if (e.key === "Tab" && node) {
        const f = Array.from(node.querySelectorAll<HTMLElement>("a,button"));
        if (!f.length) return;
        if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
        else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [drawer]);

  return (
    <div className="t-app">
      <a href="#main" className="t-btn t-btn--primary t-skip">Skip to content</a>
      <Sidebar waiting={waiting} />
      {drawer && (
        <>
          <div className="t-scrim" onClick={() => setDrawer(false)} aria-hidden />
          <div className="t-drawer" ref={drawerRef} role="dialog" aria-modal="true" aria-label="Navigation">
            <Sidebar waiting={waiting} onNavigate={() => setDrawer(false)} />
          </div>
        </>
      )}
      <div className="t-main">
        <header className="t-topbar">
          <button ref={menuBtn} type="button" className="t-btn t-btn--ghost t-btn--sm t-menu-btn" aria-label="Open navigation"
            aria-expanded={drawer} onClick={() => setDrawer(true)}>
            <Menu className="t-icon" aria-hidden />
          </button>
          <span className="t-wordmark t-show-narrow" style={{ padding: 0, fontSize: 20 }} aria-hidden>Tumi</span>
          <span className="t-topbar__company truncate">{me.company.name}</span>
          <EnvBadge mode={me.mode} disconnected={status === "disconnected"} />
          <GlobalSearch />
          <span className="ml-auto t-show-narrow" />
          <UserMenu onSignOut={onSignOut} />
        </header>
        {status === "disconnected" && (
          <div className="t-strip t-strip--down" role="status">
            <WifiOff className="t-icon" aria-hidden />
            <span>Live updates paused. Reconnecting… What you see may be out of date.</span>
          </div>
        )}
        {me.mode === "mock" && (
          <div className="t-strip t-strip--mock">
            <AlertTriangle className="t-icon" aria-hidden />
            <span>Mock mode: mock company system, mock speech, made-up demo accounts. No real customer is affected.</span>
          </div>
        )}
        <main id="main" tabIndex={-1} className="t-page outline-none">{children}</main>
      </div>
    </div>
  );
}
