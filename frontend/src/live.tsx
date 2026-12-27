import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { LiveEvent } from "./types";

type Listener = (e: LiveEvent) => void;
export type LiveStatus = "connecting" | "connected" | "disconnected";

interface LiveCtx {
  status: LiveStatus;
  subscribe: (fn: Listener) => () => void;
}

const Ctx = createContext<LiveCtx>({ status: "connecting", subscribe: () => () => {} });

/** One WebSocket per signed-in tab. Reconnects with backoff; pages refetch on reconnect. */
export function LiveProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<LiveStatus>("connecting");
  const listeners = useRef(new Set<Listener>());

  useEffect(() => {
    let ws: WebSocket | null = null;
    let stopped = false;
    let attempt = 0;
    let timer: number | undefined;
    let everConnected = false;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/api/ws`);
      ws.onopen = () => {
        attempt = 0;
        setStatus("connected");
        // after a drop, tell pages to refetch what they may have missed
        if (everConnected) listeners.current.forEach((fn) => fn({ type: "reconnected" }));
        everConnected = true;
      };
      ws.onmessage = (msg) => {
        try {
          const event = JSON.parse(msg.data) as LiveEvent;
          if (event.type === "ping") return;
          listeners.current.forEach((fn) => fn(event));
        } catch {
          /* ignore malformed frames */
        }
      };
      ws.onclose = () => {
        if (stopped) return;
        setStatus("disconnected");
        attempt += 1;
        timer = window.setTimeout(connect, Math.min(15000, 800 * 2 ** attempt));
      };
    };
    connect();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      ws?.close();
    };
  }, []);

  const subscribe = (fn: Listener) => {
    listeners.current.add(fn);
    return () => {
      listeners.current.delete(fn);
    };
  };

  return <Ctx.Provider value={{ status, subscribe }}>{children}</Ctx.Provider>;
}

export const useLive = () => useContext(Ctx);

/** Run `fn` for every live event while the component is mounted. */
export function useLiveEvents(fn: Listener) {
  const { subscribe } = useLive();
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => subscribe((e) => ref.current(e)), [subscribe]);
}
