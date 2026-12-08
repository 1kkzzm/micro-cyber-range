import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import clsx from "clsx";
import { Eraser, Minus, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  createReconnectingWs,
  type ReconnectingWsHandle,
  type WsConnKind,
  type WsConnState,
  type WsDisconnectInfo,
} from "../../lib/ws";

const FONT_SIZE_KEY = "cyberrange:terminal:fontSize";
const MIN_FONT_SIZE = 11;
const MAX_FONT_SIZE = 20;

function readInitialFontSize(): number {
  try {
    const raw = Number(localStorage.getItem(FONT_SIZE_KEY));
    if (Number.isInteger(raw) && raw >= MIN_FONT_SIZE && raw <= MAX_FONT_SIZE) return raw;
  } catch {
    /* Storage optional */
  }
  return 13;
}

const STATUS_DOT: Record<WsConnKind, string> = {
  connecting: "bg-warn",
  open: "bg-ok",
  reconnecting: "bg-warn",
  node_stopped: "bg-warn",
  unauthenticated: "bg-bad",
  unauthorized: "bg-bad",
  forbidden: "bg-bad",
  not_found: "bg-bad",
  closed: "bg-subtle",
};

const STATUS_LABEL: Record<WsConnKind, string> = {
  connecting: "Connecting…",
  open: "Connected",
  reconnecting: "Reconnecting…",
  node_stopped: "Node not running",
  unauthenticated: "Session expired",
  unauthorized: "Session expired",
  forbidden: "Forbidden",
  not_found: "No terminal",
  closed: "Closed",
};

const STATUS_CLASS: Record<WsConnKind, string> = {
  connecting: "text-warn",
  open: "text-ok",
  reconnecting: "text-warn",
  node_stopped: "text-warn",
  unauthenticated: "text-bad",
  unauthorized: "text-bad",
  forbidden: "text-bad",
  not_found: "text-bad",
  closed: "text-muted",
};

const RECONNECTABLE_STATES = new Set<WsConnKind>(["closed", "node_stopped", "unauthorized"]);

function formatDisconnectNotice({ state, code, reason, delayMs }: WsDisconnectInfo): string {
  const delaySec =
    delayMs !== undefined ? `${(delayMs / 1000).toFixed(delayMs % 1000 === 0 ? 0 : 1)}s` : "";
  const reasonSuffix = reason ? ` ${reason}` : "";

  switch (state.kind) {
    case "reconnecting": {
      const codePart = code !== undefined ? `: ${code}${reasonSuffix}` : "";
      const retryPart = delaySec ? ` — retrying in ${delaySec}` : "";
      return `\r\n\x1b[33m[connection lost${codePart}${retryPart}]\x1b[0m`;
    }
    case "node_stopped":
      return `\r\n\x1b[33m[node not running (${code ?? 4409}) — retrying in ${delaySec || "5s"}]\x1b[0m`;
    case "unauthorized":
      return `\r\n\x1b[31m[session expired (${code ?? 4401}) — too many retries]\x1b[0m`;
    case "unauthenticated":
      return "\r\n\x1b[31m[login session expired — please sign in again]\x1b[0m";
    case "forbidden":
      return `\r\n\x1b[31m[no permission to access this terminal${code ? ` (${code})` : ""}]\x1b[0m`;
    case "not_found":
      return `\r\n\x1b[31m[no terminal found for this node (${code ?? 4404})]\x1b[0m`;
    case "closed":
      return `\r\n\x1b[33m[session closed (${code ?? 1000}${reasonSuffix})]\x1b[0m`;
    default:
      return "";
  }
}

export interface WebTerminalProps {
  sandboxId: string;
  node: string;
  active?: boolean;
  nodeStatus?: string;
  reconnectSignal?: number;
  onAuthExpired?: () => void;
}

/**
 * Web terminal (Step 6 + C8 reconnect): xterm.js <-> WS /ws/sandboxes/{id}/nodes/{node}/terminal.
 * Giao thức (docs/07 §4.2): phím gõ/dán gửi bằng frame **binary** (UTF-8); lệnh điều khiển
 * {"type":"resize",cols,rows} gửi bằng frame **text**; output nhận dạng binary (ArrayBuffer).
 * Tách theo loại frame nên dán một chuỗi JSON giống lệnh resize vẫn đi thẳng vào shell.
 * Xem backend/app/services/terminal_proxy.py.
 */
export default function WebTerminal({
  sandboxId,
  node,
  active = true,
  nodeStatus,
  reconnectSignal,
  onAuthExpired,
}: WebTerminalProps) {
  const el = useRef<HTMLDivElement>(null);
  const [connState, setConnState] = useState<WsConnState>({ kind: "connecting" });
  const [fontSize, setFontSize] = useState<number>(() => readInitialFontSize());

  const activeRef = useRef(active);
  const fontSizeRef = useRef(fontSize);
  const prevActiveRef = useRef(active);
  const prevNodeStatusRef = useRef(nodeStatus);
  const prevReconnectSignalRef = useRef(reconnectSignal);
  const onAuthExpiredRef = useRef(onAuthExpired);
  const stateKindRef = useRef<WsConnKind>("connecting");
  const connRef = useRef<ReconnectingWsHandle | null>(null);
  const termRef = useRef<Terminal | null>(null);
  const fitRef = useRef<FitAddon | null>(null);
  const sendResizeRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    onAuthExpiredRef.current = onAuthExpired;
  }, [onAuthExpired]);

  useEffect(() => {
    activeRef.current = active;
    const wasActive = prevActiveRef.current;
    prevActiveRef.current = active;
    // Tránh fit khi tab đang hidden (kích thước 0x0); chỉ fit + resize + focus khi chuyển sang active.
    if (active && !wasActive) {
      fitRef.current?.fit();
      sendResizeRef.current?.();
      const term = termRef.current;
      if (term?.textarea) term.textarea.focus({ preventScroll: true });
      else term?.focus();
    }
  }, [active]);

  useEffect(() => {
    const prev = prevNodeStatusRef.current;
    prevNodeStatusRef.current = nodeStatus;
    if (nodeStatus === "running" && prev !== "running" && stateKindRef.current === "node_stopped") {
      termRef.current?.writeln("\r\n\x1b[36m[node is running — opening a new shell…]\x1b[0m");
      connRef.current?.reconnect();
    }
  }, [nodeStatus]);

  useEffect(() => {
    const prev = prevReconnectSignalRef.current;
    prevReconnectSignalRef.current = reconnectSignal;
    if (
      reconnectSignal !== undefined
      && reconnectSignal !== prev
      && RECONNECTABLE_STATES.has(stateKindRef.current)
    ) {
      termRef.current?.writeln("\r\n\x1b[36m[opening a new shell…]\x1b[0m");
      connRef.current?.reconnect();
    }
  }, [reconnectSignal]);

  useEffect(() => {
    if (!el.current || !sandboxId || !node) return;
    const term = new Terminal({
      cursorBlink: true,
      fontSize: fontSizeRef.current,
      fontFamily: "var(--font-mono)",
      theme: {
        background: "#0b121f",
        foreground: "#e2e8f0",
        cursor: "#9fef00",
        selectionBackground: "#213624",
      },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(el.current);
    if (activeRef.current) fit.fit();

    termRef.current = term;
    fitRef.current = fit;

    let hadDisconnect = false;
    const sendResize = () => {
      connRef.current?.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
    };
    sendResizeRef.current = sendResize;

    const conn = createReconnectingWs({
      path: `/ws/sandboxes/${sandboxId}/nodes/${node}/terminal`,
      stopOnNormal: true,
      binaryType: "arraybuffer",
      onAuthExpired: () => onAuthExpiredRef.current?.(),
      onStateChange: (next) => {
        stateKindRef.current = next.kind;
        setConnState(next);
      },
      onOpen: () => {
        if (hadDisconnect) {
          term.writeln("\r\n\x1b[32m[reconnected]\x1b[0m\r\n");
        }
        if (activeRef.current) {
          fit.fit();
          sendResize();
          if (term.textarea) term.textarea.focus({ preventScroll: true });
          else term.focus();
        }
      },
      onMessage: (m) => {
        term.write(typeof m.data === "string" ? m.data : new Uint8Array(m.data as ArrayBuffer));
      },
      onDisconnect: (info) => {
        hadDisconnect = true;
        const msg = formatDisconnectNotice(info);
        if (msg) term.writeln(msg);
      },
    });
    connRef.current = conn;

    const encoder = new TextEncoder();
    const onData = term.onData((d) => conn.send(encoder.encode(d)));
    // onBinary: dữ liệu không phải UTF-8 (vd. báo cáo chuột X10), mỗi ký tự là một byte 0-255.
    const onBinary = term.onBinary((d) => conn.send(Uint8Array.from(d, (c) => c.charCodeAt(0))));
    const ro = new ResizeObserver(() => {
      if (!activeRef.current) return;
      fit.fit();
      sendResize();
    });
    ro.observe(el.current);

    return () => {
      ro.disconnect();
      onData.dispose();
      onBinary.dispose();
      conn.dispose();
      term.dispose();
      connRef.current = null;
      termRef.current = null;
      fitRef.current = null;
      sendResizeRef.current = null;
    };
  }, [sandboxId, node]);

  const handleManualReconnect = () => {
    termRef.current?.writeln("\r\n\x1b[36m[opening a new shell…]\x1b[0m");
    connRef.current?.reconnect();
  };

  const changeFontSize = (delta: number) => {
    const next = Math.min(MAX_FONT_SIZE, Math.max(MIN_FONT_SIZE, fontSizeRef.current + delta));
    if (next === fontSizeRef.current) return;
    fontSizeRef.current = next;
    setFontSize(next);
    try {
      localStorage.setItem(FONT_SIZE_KEY, String(next));
    } catch {
      /* Storage optional */
    }
    if (termRef.current?.options) {
      termRef.current.options.fontSize = next;
    }
    if (activeRef.current) {
      fitRef.current?.fit();
      sendResizeRef.current?.();
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 px-1 py-2 text-xs text-muted">
        <div className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className={clsx("inline-block size-2 rounded-full", STATUS_DOT[connState.kind])}
          />
          <span className="font-mono text-fg">{node}</span>
          <span className={STATUS_CLASS[connState.kind]}>{STATUS_LABEL[connState.kind]}</span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            className="btn-ghost btn-sm"
            aria-label={`Decrease terminal font size (${fontSize}px)`}
            title="Smaller font"
            disabled={fontSize <= MIN_FONT_SIZE}
            onClick={() => changeFontSize(-1)}
          >
            <Minus size={12} aria-hidden="true" />
          </button>
          <span className="px-1 font-mono text-[11px] tabular text-subtle">{fontSize}px</span>
          <button
            type="button"
            className="btn-ghost btn-sm"
            aria-label={`Increase terminal font size (${fontSize}px)`}
            title="Larger font"
            disabled={fontSize >= MAX_FONT_SIZE}
            onClick={() => changeFontSize(1)}
          >
            <Plus size={12} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn-ghost btn-sm"
            aria-label={`Clear terminal ${node}`}
            title="Clear output"
            onClick={() => termRef.current?.clear?.()}
          >
            <Eraser size={12} aria-hidden="true" /> Clear
          </button>
          {RECONNECTABLE_STATES.has(connState.kind) && (
            <button type="button" onClick={handleManualReconnect} className="btn-ghost btn-sm">
              Reconnect
            </button>
          )}
        </div>
      </div>
      <div ref={el} className="min-h-0 min-w-0 flex-1 overflow-hidden rounded-control border border-line bg-canvas p-1.5" />
    </div>
  );
}
