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
export function useSandboxEvents(sandboxId: string, onEvent: (e: SandboxEvent) => void, onOpen?: () => void) {
  useEventStream<SandboxEvent>(`/ws/sandboxes/${sandboxId}/events`, onEvent, onOpen);
}

export function useEventStream<T>(path: string, onEvent: (event: T) => void, onOpen?: () => void) {
  const handler = useRef(onEvent);
  const connected = useRef(onOpen);
  useEffect(() => {
    handler.current = onEvent;
    connected.current = onOpen;
  }, [onEvent, onOpen]);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout>;

    const connect = async () => {
      try {
        const url = await wsUrl(path);
        if (closed) return;
        ws = new WebSocket(url);
      } catch {
        if (!closed) schedule();
        return;
      }
      ws.onopen = () => {
        if (closed) return;
        attempt = 0;
        connected.current?.();
      };
      ws.onmessage = (m) => handler.current(JSON.parse(m.data) as T);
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
  }, [path]);
}
