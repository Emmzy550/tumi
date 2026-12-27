import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { safeNext } from "./nav";
import { api, ApiError, setSignedOutHandler } from "./api";
import { AppShell } from "./components/AppShell";
import { Skeleton } from "./components/ui";
import { MeContext } from "./hooks";
import { LiveProvider } from "./live";
import CallDetail from "./pages/CallDetail";
import CallHistory from "./pages/CallHistory";
import Conversation from "./pages/Conversation";
import DataTraining from "./pages/DataTraining";
import Handovers from "./pages/Handovers";
import LiveCalls from "./pages/LiveCalls";
import Login from "./pages/Login";
import NotFound from "./pages/NotFound";
import Promises from "./pages/Promises";
import Rules from "./pages/Rules";
import SettingsPage from "./pages/Settings";
import Simulator from "./pages/Simulator";
import Tickets from "./pages/Tickets";
import Today from "./pages/Today";
import type { Me } from "./types";

/** Signed in while on /login: go to the page the user wanted, if it is internal. */
function AfterSignIn() {
  const { search } = useLocation();
  return <Navigate to={safeNext(new URLSearchParams(search).get("next"))} replace />;
}

type AuthState = { status: "loading" } | { status: "signed_out"; reason?: string } | { status: "signed_in"; me: Me } | { status: "error"; message: string };

export default function App() {
  const [auth, setAuth] = useState<AuthState>({ status: "loading" });
  const location = useLocation();
  const navigate = useNavigate();

  // Signed out on some page: remember it as ?next= so we can return after sign-in.
  useEffect(() => {
    if (auth.status !== "signed_out" || location.pathname === "/login") return;
    const here = location.pathname + location.search + location.hash;
    navigate(here === "/" ? "/login" : `/login?next=${encodeURIComponent(here)}`, { replace: true });
  }, [auth.status, location, navigate]);

  // After sign-in we stay on /login?next=… until the account is loaded; the /login
  // route then forwards to the (checked) page. No race with the redirect above.
  const signedIn = useCallback(() => loadMeRef.current(), []);

  const loadMe = useCallback(() => {
    api.get<Me>("/me")
      .then((me) => setAuth({ status: "signed_in", me }))
      .catch((e: ApiError) => setAuth(e.status === 401 ? { status: "signed_out" } : { status: "error", message: e.message }));
  }, []);
  const loadMeRef = useRef(loadMe);
  loadMeRef.current = loadMe;

  useEffect(() => {
    loadMe();
    setSignedOutHandler(() => setAuth({ status: "signed_out", reason: "Your session ended. Sign in again to continue." }));
  }, [loadMe]);

  const signOut = useCallback(async () => {
    try { await api.post("/auth/logout"); } catch { /* already signed out */ }
    navigate("/login", { replace: true }); // a deliberate sign-out doesn't come back to the same page
    setAuth({ status: "signed_out" });
  }, [navigate]);

  if (auth.status === "loading") {
    return (
      <div className="grid place-items-center h-full" aria-busy="true" aria-label="Loading Tumi">
        <div className="w-[240px] t-stack"><div className="t-wordmark" style={{ padding: 0 }}>Tumi</div><Skeleton h={8} /></div>
      </div>
    );
  }
  if (auth.status === "error") {
    return (
      <div className="grid place-items-center h-full p-s5">
        <div className="t-empty t-empty--error max-w-[480px]" role="alert">
          <div className="t-empty__title">Couldn't reach the Tumi server</div>
          <div className="t-empty__body">{auth.message}</div>
          <button type="button" className="t-btn t-btn--secondary t-btn--sm" onClick={loadMe}>Retry</button>
        </div>
      </div>
    );
  }
  if (auth.status === "signed_out") {
    return <Login reason={auth.reason} onSignedIn={signedIn} />;
  }

  return (
    <MeContext.Provider value={auth.me}>
      <LiveProvider>
        <AppShell onSignOut={signOut}>
          <Routes>
            <Route path="/" element={<Today />} />
            <Route path="/live" element={<LiveCalls />} />
            <Route path="/live/:id" element={<LiveCalls />} />
            <Route path="/calls" element={<CallHistory />} />
            <Route path="/calls/:id" element={<CallDetail />} />
            <Route path="/handovers" element={<Handovers />} />
            <Route path="/promises" element={<Promises />} />
            <Route path="/tickets" element={<Tickets />} />
            <Route path="/conversation" element={<Conversation />} />
            <Route path="/rules" element={<Rules />} />
            <Route path="/simulator" element={<Simulator />} />
            <Route path="/training" element={<DataTraining />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/login" element={<AfterSignIn />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </AppShell>
      </LiveProvider>
    </MeContext.Provider>
  );
}
