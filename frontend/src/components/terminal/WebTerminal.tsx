import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import { useEffect, useRef, useState } from "react";
import { wsUrl } from "../../lib/ws";

/**
 * Web terminal (Step 6): xterm.js <-> WS /ws/sandboxes/{id}/nodes/{node}/terminal.
 * Giao thức (docs/07 §4.2): phím gõ/dán gửi bằng frame **binary** (UTF-8); lệnh điều khiển
 * {"type":"resize",cols,rows} gửi bằng frame **text**; output nhận dạng binary (ArrayBuffer).
 * Tách theo loại frame nên dán một chuỗi JSON giống lệnh resize vẫn đi thẳng vào shell.
 * Xem backend/app/services/terminal_proxy.py.
 */
export default function WebTerminal({ sandboxId, node }: { sandboxId: string; node: string }) {
  const el = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"connecting" | "open" | "closed">("connecting");

  useEffect(() => {
    if (!el.current) return;
    const term = new Terminal({
      cursorBlink: true,
      fontSize: 13,
      fontFamily: "var(--font-mono)",
      theme: { background: "#020617" },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(el.current);
    fit.fit();

    let ws: WebSocket | null = null;
    let disposed = false;
    const sendResize = () =>
      ws?.readyState === WebSocket.OPEN &&
      ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));

    (async () => {
      try {
        ws = new WebSocket(await wsUrl(`/ws/sandboxes/${sandboxId}/nodes/${node}/terminal`));
      } catch (e) {
        term.writeln(`\x1b[31mKhông lấy được WS ticket: ${String(e)}\x1b[0m`);
        setState("closed");
        return;
      }
      if (disposed) return ws.close();
      ws.binaryType = "arraybuffer";
      ws.onopen = () => {
        setState("open");
        sendResize();
        term.focus();
      };
      ws.onmessage = (m) =>
        term.write(typeof m.data === "string" ? m.data : new Uint8Array(m.data as ArrayBuffer));
      ws.onclose = (ev) => {
        setState("closed");
        term.writeln(`\r\n\x1b[33m[mất kết nối: ${ev.code} ${ev.reason}]\x1b[0m`);
      };
    })();

    const encoder = new TextEncoder();
    const sendInput = (bytes: Uint8Array) => ws?.readyState === WebSocket.OPEN && ws.send(bytes);
    const onData = term.onData((d) => sendInput(encoder.encode(d)));
    // onBinary: dữ liệu không phải UTF-8 (vd. báo cáo chuột X10), mỗi ký tự là một byte 0-255.
    const onBinary = term.onBinary((d) => sendInput(Uint8Array.from(d, (c) => c.charCodeAt(0))));
    const ro = new ResizeObserver(() => {
      fit.fit();
      sendResize();
    });
    ro.observe(el.current);

    return () => {
      disposed = true;
      ro.disconnect();
      onData.dispose();
      onBinary.dispose();
      ws?.close();
      term.dispose();
    };
  }, [sandboxId, node]);

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-2 py-1 text-xs text-slate-400">
        <span className="font-mono">{node}</span>
        <span className={state === "open" ? "text-green-400" : "text-amber-400"}>{state}</span>
      </div>
      <div ref={el} className="min-h-[320px] flex-1 rounded-md bg-slate-950 p-1" />
    </div>
  );
}
