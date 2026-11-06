import { useEffect, useRef } from "react";
import { api } from "../api/client";
import type { SandboxEvent } from "../api/types";

/** Lấy vé 1 lần rồi dựng URL WebSocket cùng origin (nginx/vite proxy /ws). */
export async function wsUrl(path: string): Promise<string> {
  const { ticket } = await api<{ ticket: string }>("/auth/ws-ticket", { method: "POST" });
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}${path}?ticket=${encodeURIComponent(ticket)}`;
}

/**
 * Subscribe event realtime của sandbox, tự reconnect (backoff tối đa 10s).
 * Spec: node status lên graph < 1s -> event push, KHÔNG polling.
 */
export function useSandboxEvents(sandboxId: string, onEvent: (e: SandboxEvent) => void) {
  const handler = useRef(onEvent);
  useEffect(() => {
    handler.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout>;

    const connect = async () => {
      try {
        ws = new WebSocket(await wsUrl(`/ws/sandboxes/${sandboxId}/events`));
      } catch {
        return schedule();
      }
      ws.onopen = () => (attempt = 0);
      ws.onmessage = (m) => handler.current(JSON.parse(m.data) as SandboxEvent);
      ws.onclose = () => !closed && schedule();
    };
    const schedule = () => {
      attempt += 1;
      timer = setTimeout(connect, Math.min(10_000, 500 * 2 ** attempt));
    };

    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, [sandboxId]);
}
