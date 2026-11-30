import { useEffect, useRef } from "react";
import { ApiError, api } from "../api/client";
import type { SandboxEvent } from "../api/types";

/** Mã đóng WebSocket chuẩn hóa theo docs/07 §4.1 & §4.2. */
export const WS_CLOSE = {
  NORMAL: 1000,
  UNAUTHORIZED: 4401,
  FORBIDDEN: 4403,
  NOT_FOUND: 4404,
  NOT_RUNNING: 4409,
} as const;

export const MAX_AUTH_RETRIES = 3;
/**
 * Backend luôn accept() rồi mới close(4401|4403|4404|4409), nên onopen luôn chạy
 * trước onclose. Chỉ reset bộ đếm retry khi kết nối ổn định qua ngưỡng này hoặc
 * khi nhận được dữ liệu thật từ server.
 */
export const STABLE_CONNECTION_MS = 2_000;

export type WsConnKind =
  | "connecting"
  | "open"
  | "reconnecting"
  | "node_stopped"
  | "unauthenticated"
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "closed";

export interface WsConnState {
  kind: WsConnKind;
  attempt?: number;
  delayMs?: number;
  code?: number;
  reason?: string;
}

export interface WsDisconnectInfo {
  state: WsConnState;
  code?: number;
  reason?: string;
  delayMs?: number;
  error?: unknown;
}

export interface ReconnectingWsOptions {
  path: string;
  streamReady?: boolean;
  /** true cho terminal (1000 dừng hẳn), false cho event stream (1000 tự reconnect). */
  stopOnNormal?: boolean;
  binaryType?: BinaryType;
  onOpen?: (ws: WebSocket) => void;
  onMessage?: (ev: MessageEvent) => void;
  onStateChange?: (state: WsConnState) => void;
  onAuthExpired?: () => void;
  onDisconnect?: (info: WsDisconnectInfo) => void;
}

export interface ReconnectingWsHandle {
  send: (data: string | ArrayBufferLike | Blob | ArrayBufferView) => boolean;
  reconnect: () => void;
  dispose: () => void;
}

export interface SandboxEventsOptions {
  onAuthExpired?: () => void;
  onStateChange?: (state: WsConnState) => void;
  onOpen?: () => void;
  onReady?: () => void;
}

function normalBackoffMs(attempt: number): number {
  return Math.min(10_000, 500 * 2 ** attempt);
}

function longBackoffMs(attempt: number): number {
  return Math.min(30_000, 5_000 * 2 ** attempt);
}

export async function wsTicket(): Promise<string> {
  const { ticket } = await api<{ ticket: string }>("/auth/ws-ticket", { method: "POST" });
  return ticket;
}

/** Lấy vé 1 lần rồi dựng URL WebSocket cùng origin (nginx/vite proxy /ws). */
export async function wsUrl(path: string, streamReady = false): Promise<string> {
  const ticket = await wsTicket();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const params = new URLSearchParams({ ticket });
  if (streamReady) params.set("stream_ready", "true");
  return `${proto}://${location.host}${path}?${params}`;
}

/**
 * Quản lý vòng đời WebSocket có lấy vé mới mỗi lượt, backoff có giới hạn theo mã đóng,
 * stability timer chống reset sớm khi backend accept-rồi-close, và chặn race khi dispose.
 */
export function createReconnectingWs(opts: ReconnectingWsOptions): ReconnectingWsHandle {
  let disposed = false;
  let gen = 0;
  let attempt = 0;
  let authRetries = 0;
  let currentWs: WebSocket | null = null;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;
  let stabilityTimer: ReturnType<typeof setTimeout> | null = null;

  const clearRetryTimer = () => {
    if (retryTimer !== null) {
      clearTimeout(retryTimer);
      retryTimer = null;
    }
  };

  const clearStabilityTimer = () => {
    if (stabilityTimer !== null) {
      clearTimeout(stabilityTimer);
      stabilityTimer = null;
    }
  };

  const clearTimers = () => {
    clearRetryTimer();
    clearStabilityTimer();
  };

  const closeCurrentSocket = () => {
    if (!currentWs) return;
    const ws = currentWs;
    currentWs = null;
    ws.onopen = null;
    ws.onmessage = null;
    ws.onerror = null;
    ws.onclose = null;
    ws.close();
  };

  const emitState = (state: WsConnState) => {
    if (!disposed) opts.onStateChange?.(state);
  };

  const scheduleRetry = (delayMs: number) => {
    if (disposed) return;
    clearRetryTimer();
    const scheduledGen = gen;
    retryTimer = setTimeout(() => {
      retryTimer = null;
      if (disposed || scheduledGen !== gen) return;
      void connect(true);
    }, delayMs);
  };

  const connect = async (isRetry: boolean) => {
    if (disposed) return;
    const myGen = ++gen;
    clearTimers();
    closeCurrentSocket();
    emitState({ kind: isRetry ? "reconnecting" : "connecting" });

    let url: string;
    try {
      url = await wsUrl(opts.path, opts.streamReady);
    } catch (err) {
      if (disposed || myGen !== gen) return;
      if (err instanceof ApiError) {
        if (err.status === 401) {
          const state: WsConnState = { kind: "unauthenticated" };
          emitState(state);
          opts.onDisconnect?.({ state, error: err });
          opts.onAuthExpired?.();
          return;
        }
        if (err.status === 403) {
          const state: WsConnState = { kind: "forbidden" };
          emitState(state);
          opts.onDisconnect?.({ state, error: err });
          return;
        }
      }
      const delayMs = normalBackoffMs(attempt);
      attempt += 1;
      const state: WsConnState = { kind: "reconnecting", attempt, delayMs };
      emitState(state);
      opts.onDisconnect?.({ state, delayMs, error: err });
      scheduleRetry(delayMs);
      return;
    }

    if (disposed || myGen !== gen) return;

    const ws = new WebSocket(url);
    if (opts.binaryType) ws.binaryType = opts.binaryType;
    currentWs = ws;

    ws.onopen = () => {
      if (disposed || myGen !== gen || ws !== currentWs) return;
      emitState({ kind: "open" });
      opts.onOpen?.(ws);
      clearStabilityTimer();
      stabilityTimer = setTimeout(() => {
        stabilityTimer = null;
        if (disposed || myGen !== gen || ws !== currentWs) return;
        attempt = 0;
        authRetries = 0;
      }, STABLE_CONNECTION_MS);
    };

    ws.onmessage = (ev) => {
      if (disposed || myGen !== gen || ws !== currentWs) return;
      clearStabilityTimer();
      attempt = 0;
      authRetries = 0;
      opts.onMessage?.(ev);
    };

    ws.onclose = (ev) => {
      if (disposed || myGen !== gen || ws !== currentWs) return;
      clearStabilityTimer();
      currentWs = null;

      const { code, reason } = ev;

      if (code === WS_CLOSE.UNAUTHORIZED) {
        if (authRetries < MAX_AUTH_RETRIES) {
          authRetries += 1;
          const delayMs = normalBackoffMs(attempt);
          attempt += 1;
          const state: WsConnState = { kind: "reconnecting", attempt, delayMs, code, reason };
          emitState(state);
          opts.onDisconnect?.({ state, code, reason, delayMs });
          scheduleRetry(delayMs);
          return;
        }
        const state: WsConnState = { kind: "unauthorized", code, reason };
        emitState(state);
        opts.onDisconnect?.({ state, code, reason });
        return;
      }

      if (code === WS_CLOSE.FORBIDDEN) {
        const state: WsConnState = { kind: "forbidden", code, reason };
        emitState(state);
        opts.onDisconnect?.({ state, code, reason });
        return;
      }

      if (code === WS_CLOSE.NOT_FOUND) {
        const state: WsConnState = { kind: "not_found", code, reason };
        emitState(state);
        opts.onDisconnect?.({ state, code, reason });
        return;
      }

      if (code === WS_CLOSE.NOT_RUNNING) {
        const delayMs = longBackoffMs(attempt);
        attempt += 1;
        const state: WsConnState = { kind: "node_stopped", attempt, delayMs, code, reason };
        emitState(state);
        opts.onDisconnect?.({ state, code, reason, delayMs });
        scheduleRetry(delayMs);
        return;
      }

      if (code === WS_CLOSE.NORMAL && opts.stopOnNormal) {
        const state: WsConnState = { kind: "closed", code, reason };
        emitState(state);
        opts.onDisconnect?.({ state, code, reason });
        return;
      }

      const delayMs = normalBackoffMs(attempt);
      attempt += 1;
      const state: WsConnState = { kind: "reconnecting", attempt, delayMs, code, reason };
      emitState(state);
      opts.onDisconnect?.({ state, code, reason, delayMs });
      scheduleRetry(delayMs);
    };
  };

  void connect(false);

  return {
    send: (data) => {
      if (disposed || !currentWs || currentWs.readyState !== WebSocket.OPEN) return false;
      currentWs.send(data);
      return true;
    },
    reconnect: () => {
      if (disposed) return;
      clearTimers();
      closeCurrentSocket();
      attempt = 0;
      authRetries = 0;
      void connect(false);
    },
    dispose: () => {
      if (disposed) return;
      disposed = true;
      gen += 1;
      clearTimers();
      closeCurrentSocket();
    },
  };
}

/**
 * Subscribe event realtime của sandbox, tự reconnect (backoff tối đa 10s).
 * Spec: node status lên graph < 1s -> event push, KHÔNG polling.
 */
export function useSandboxEvents(
  sandboxId: string,
  onEvent: (e: SandboxEvent) => void,
  options?: SandboxEventsOptions,
) {
  const path = sandboxId ? `/ws/sandboxes/${sandboxId}/events` : null;
  useEventStream(path, onEvent, options);
}

export function useEventStream<T extends { type: string }>(
  path: string | null,
  onEvent: (event: T) => void,
  options?: SandboxEventsOptions,
) {
  const handlerRef = useRef(onEvent);
  const optionsRef = useRef(options);
  const streamReady = Boolean(options?.onReady);

  useEffect(() => {
    handlerRef.current = (event) => {
      if (event?.type === "stream.ready") {
        options?.onReady?.();
        return;
      }
      onEvent(event);
    };
    optionsRef.current = options;
  }, [onEvent, options]);

  useEffect(() => {
    if (!path) return;
    const conn = createReconnectingWs({
      path,
      streamReady,
      stopOnNormal: false,
      onOpen: () => optionsRef.current?.onOpen?.(),
      onStateChange: (state) => optionsRef.current?.onStateChange?.(state),
      onAuthExpired: () => optionsRef.current?.onAuthExpired?.(),
      onMessage: (m) => {
        if (typeof m.data !== "string") return;
        let parsed: unknown;
        try {
          parsed = JSON.parse(m.data);
        } catch {
          return;
        }
        if (
          parsed === null || typeof parsed !== "object" || !("type" in parsed)
          || typeof parsed.type !== "string" || !parsed.type.trim()
        ) return;
        handlerRef.current(parsed as T);
      },
    });
    return () => conn.dispose();
  }, [path, streamReady]);
}
