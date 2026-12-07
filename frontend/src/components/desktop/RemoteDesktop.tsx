import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { wsTicket } from "../../lib/ws";
import { loadGuacamole } from "./guacamole";

type DesktopStatus = "connecting" | "online" | "closed" | "failed";
const STATUS_TEXT: Record<DesktopStatus, string> = {
  connecting: "Opening desktop…",
  online: "Desktop connected",
  closed: "Desktop session closed",
  failed: "Could not open desktop",
};

export default function RemoteDesktop({
  sandboxId,
  node,
  onAuthExpired,
}: {
  sandboxId: string;
  node: string;
  onAuthExpired: () => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const controls = useRef<HTMLButtonElement>(null);
  const [status, setStatus] = useState<DesktopStatus>("connecting");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const container = host.current;
    if (!container) return;
    let finished = false;
    let dispose = () => {};
    const finish = (next: "closed" | "failed") => {
      if (finished) return;
      finished = true;
      dispose();
      setStatus(next);
    };

    async function connect(target: HTMLDivElement) {
      const guacamole = await loadGuacamole();
      if (finished) return;
      const ticket = await wsTicket();
      if (finished) return;
      const path = `/ws/sandboxes/${encodeURIComponent(sandboxId)}/nodes/${encodeURIComponent(node)}/desktop`;
      const tunnel = new guacamole.WebSocketTunnel(path);
      const client = new guacamole.Client(tunnel);
      const display = client.getDisplay();
      const screen = display.getElement();
      screen.tabIndex = 0;
      screen.setAttribute("role", "group");
      screen.setAttribute("aria-label", `Remote screen of ${node}`);
      screen.addEventListener("pointerdown", () => screen.focus({ preventScroll: true }));
      screen.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && event.shiftKey) {
          event.preventDefault();
          event.stopImmediatePropagation();
          controls.current?.focus();
        }
      }, true);
      const keyboard = new guacamole.Keyboard(screen);
      keyboard.onkeydown = (key) => {
        client.sendKeyEvent(1, key);
        return false;
      };
      keyboard.onkeyup = (key) => client.sendKeyEvent(0, key);
      screen.addEventListener("blur", () => keyboard.reset());
      let pointer = { x: 0, y: 0 };
      const locatePointer = ({ clientX, clientY }: MouseEvent) => {
        const { left, top } = screen.getBoundingClientRect();
        pointer = { x: clientX - left, y: clientY - top };
      };
      // Guacamole's offset-parent calculation misses nested scroll containers.
      for (const event of ["mousemove", "mousedown", "mouseup", "wheel"] as const) {
        screen.addEventListener(event, locatePointer, { capture: true, passive: true });
      }
      const mouse = new guacamole.Mouse(screen);
      mouse.onEach(["mousedown", "mousemove", "mouseup"], (event) => {
        client.sendMouseState({ ...event.state, ...pointer }, true);
      });
      mouse.on("mouseout", () => display.showCursor(false));

      let connected = false;
      let requestedWidth = 0;
      const fit = () => {
        if (!target.clientWidth) return;
        if (display.getWidth()) display.scale(Math.min(target.clientWidth / display.getWidth(), 1));
        const width = Math.min(1920, Math.max(320, target.clientWidth));
        if (connected && requestedWidth !== width) {
          requestedWidth = width;
          client.sendSize(width, Math.round(width * 0.75));
        }
      };
      const resize = new ResizeObserver(fit);
      dispose = () => {
        resize.disconnect();
        display.onresize = null;
        keyboard.reset();
        keyboard.onkeydown = null;
        keyboard.onkeyup = null;
        client.onstatechange = null;
        client.onerror = null;
        tunnel.onstatechange = null;
        tunnel.onerror = null;
        client.disconnect();
        screen.remove();
        dispose = () => {};
      };
      display.onresize = fit;
      resize.observe(target);
      client.onstatechange = (state) => {
        if (state === guacamole.Client.State.CONNECTED) {
          connected = true;
          setStatus("online");
          fit();
        }
        if (state === guacamole.Client.State.DISCONNECTED) finish("closed");
      };
      tunnel.onstatechange = (state) => {
        if (state === guacamole.Tunnel.State.CLOSED) finish(connected ? "closed" : "failed");
      };
      client.onerror = tunnel.onerror = () => finish("failed");
      target.replaceChildren(screen);
      client.connect(new URLSearchParams({ ticket }).toString());
    }

    void connect(container).catch((error: unknown) => {
      if (finished) return;
      finish("failed");
      if (error instanceof ApiError && error.status === 401) onAuthExpired();
    });
    return () => {
      finished = true;
      dispose();
    };
  }, [sandboxId, node, attempt, onAuthExpired]);

  return (
    <div className="space-y-2 p-2">
      <p role="status" className="text-sm text-muted">{STATUS_TEXT[status]}</p>
      {(status === "closed" || status === "failed") && (
        <button type="button" className="btn-ghost btn-sm" onClick={() => {
          setStatus("connecting");
          setAttempt((value) => value + 1);
        }}>
          Retry
        </button>
      )}
      {status === "online" && (
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-ghost btn-sm" ref={controls} onClick={() => {
            const screen = host.current?.firstElementChild;
            if (screen instanceof HTMLElement) screen.focus();
          }}>
            Desktop controls
          </button>
          <span className="text-xs text-muted">Press Shift+Esc to return the keyboard to the lab page.</span>
        </div>
      )}
      <div ref={host} className="min-w-0 overflow-auto rounded-control border border-line bg-canvas" />
    </div>
  );
}
