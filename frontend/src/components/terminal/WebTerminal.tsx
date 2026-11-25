import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import { useEffect, useRef, useState } from "react";
import {
  createReconnectingWs,
  type ReconnectingWsHandle,
  type WsConnKind,
  type WsConnState,
  type WsDisconnectInfo,
} from "../../lib/ws";

const STATUS_LABEL: Record<WsConnKind, string> = {
  connecting: "Đang kết nối…",
  open: "Đã kết nối",
  reconnecting: "Đang kết nối lại…",
  node_stopped: "Node chưa chạy",
  unauthenticated: "Phiên hết hạn",
  unauthorized: "Phiên hết hạn",
  forbidden: "Không có quyền",
  not_found: "Không có terminal",
  closed: "Đã đóng",
};

const STATUS_CLASS: Record<WsConnKind, string> = {
  connecting: "text-amber-400",
  open: "text-green-400",
  reconnecting: "text-amber-400",
  node_stopped: "text-amber-400",
  unauthenticated: "text-rose-400",
  unauthorized: "text-rose-400",
  forbidden: "text-rose-400",
  not_found: "text-rose-400",
  closed: "text-slate-400",
};

const RECONNECTABLE_STATES = new Set<WsConnKind>(["closed", "node_stopped", "unauthorized"]);

function formatDisconnectNotice({ state, code, reason, delayMs }: WsDisconnectInfo): string {
  const delaySec =
    delayMs !== undefined ? `${(delayMs / 1000).toFixed(delayMs % 1000 === 0 ? 0 : 1)}s` : "";
  const reasonSuffix = reason ? ` ${reason}` : "";

  switch (state.kind) {
    case "reconnecting": {
      const codePart = code !== undefined ? `: ${code}${reasonSuffix}` : "";
      const retryPart = delaySec ? ` — đang thử lại sau ${delaySec}` : "";
      return `\r\n\x1b[33m[mất kết nối${codePart}${retryPart}]\x1b[0m`;
    }
    case "node_stopped":
      return `\r\n\x1b[33m[node chưa chạy (${code ?? 4409}) — thử lại sau ${delaySec || "5s"}]\x1b[0m`;
    case "unauthorized":
      return `\r\n\x1b[31m[phiên hết hạn (${code ?? 4401}) — vượt quá số lần thử lại]\x1b[0m`;
    case "unauthenticated":
      return "\r\n\x1b[31m[phiên đăng nhập hết hạn — vui lòng đăng nhập lại]\x1b[0m";
    case "forbidden":
      return `\r\n\x1b[31m[không có quyền truy cập terminal${code ? ` (${code})` : ""}]\x1b[0m`;
    case "not_found":
      return `\r\n\x1b[31m[không tìm thấy terminal cho node này (${code ?? 4404})]\x1b[0m`;
    case "closed":
      return `\r\n\x1b[33m[đã đóng phiên (${code ?? 1000}${reasonSuffix})]\x1b[0m`;
    default:
      return "";
  }
}

export interface WebTerminalProps {
  sandboxId: string;
  node: string;
  active?: boolean;
  nodeStatus?: string;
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
  onAuthExpired,
}: WebTerminalProps) {
  const el = useRef<HTMLDivElement>(null);
  const [connState, setConnState] = useState<WsConnState>({ kind: "connecting" });

  const activeRef = useRef(active);
  const prevActiveRef = useRef(active);
  const prevNodeStatusRef = useRef(nodeStatus);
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
      termRef.current?.focus();
    }
  }, [active]);

  useEffect(() => {
    const prev = prevNodeStatusRef.current;
    prevNodeStatusRef.current = nodeStatus;
    if (nodeStatus === "running" && prev !== "running" && stateKindRef.current === "node_stopped") {
      termRef.current?.writeln("\r\n\x1b[36m[node đã chạy — đang mở shell mới…]\x1b[0m");
      connRef.current?.reconnect();
    }
  }, [nodeStatus]);

  useEffect(() => {
    if (!el.current || !sandboxId || !node) return;
    const term = new Terminal({
      cursorBlink: true,
      fontSize: 13,
      fontFamily: "var(--font-mono)",
      theme: { background: "#020617" },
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
          term.writeln("\r\n\x1b[32m[đã kết nối lại]\x1b[0m\r\n");
        }
        if (activeRef.current) {
          fit.fit();
          sendResize();
          term.focus();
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
    termRef.current?.writeln("\r\n\x1b[36m[đang mở shell mới…]\x1b[0m");
    connRef.current?.reconnect();
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-2 py-1 text-xs text-slate-400">
        <span className="font-mono">{node}</span>
        <div className="flex items-center gap-2">
          <span className={STATUS_CLASS[connState.kind]}>{STATUS_LABEL[connState.kind]}</span>
          {RECONNECTABLE_STATES.has(connState.kind) && (
            <button
              type="button"
              onClick={handleManualReconnect}
              className="rounded border border-slate-700 px-1.5 py-0.5 text-slate-200 hover:bg-slate-800"
            >
              Kết nối lại
            </button>
          )}
        </div>
      </div>
      <div ref={el} className="min-h-[320px] flex-1 rounded-md bg-slate-950 p-1" />
    </div>
  );
}
