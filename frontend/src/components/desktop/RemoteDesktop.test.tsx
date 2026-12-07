// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/client";
import { wsTicket } from "../../lib/ws";
import { loadGuacamole } from "./guacamole";
import RemoteDesktop from "./RemoteDesktop";

vi.mock("../../lib/ws", () => ({ wsTicket: vi.fn() }));
vi.mock("./guacamole", () => ({ loadGuacamole: vi.fn() }));

const ticket = vi.mocked(wsTicket);
const load = vi.mocked(loadGuacamole);

class Tunnel {
  onerror = vi.fn();
  onstatechange = vi.fn();
  constructor(public path: string) {
    tunnels.push(this);
  }
}

class Client {
  static State = { CONNECTED: 3, DISCONNECTED: 5 };
  connect = vi.fn();
  disconnect = vi.fn();
  sendSize = vi.fn();
  sendKeyEvent = vi.fn();
  sendMouseState = vi.fn();
  onerror = vi.fn();
  onstatechange = vi.fn<(state: number) => void>();
  getDisplay = () => ({
    getElement: () => document.createElement("div"),
    getWidth: () => 1024,
    scale: vi.fn(),
    showCursor: vi.fn(),
    onresize: null,
  });
  constructor() {
    clients.push(this);
  }
}

const clients: Client[] = [];
const tunnels: Tunnel[] = [];
const stopResize = vi.fn();

beforeEach(() => {
  clients.length = tunnels.length = 0;
  vi.resetAllMocks();
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect = stopResize;
  });
  load.mockResolvedValue({
    Client,
    WebSocketTunnel: Tunnel,
    Tunnel: { State: { CLOSED: 2 } },
    Keyboard: class {
      reset() {}
      onkeydown = null;
      onkeyup = null;
    },
    Mouse: class {
      constructor(private element: HTMLElement) {}
      onEach(names: string[], callback: (event: {
        state: { x: number; y: number; left: boolean; middle: boolean; right: boolean; up: boolean; down: boolean };
      }) => void) {
        for (const name of names) {
          this.element.addEventListener(name, () => callback({
            state: { x: 11, y: -15, left: true, middle: false, right: false, up: false, down: false },
          }));
        }
      }
      on() {}
    },
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("RemoteDesktop", () => {
  it("maps mouse clicks relative to the visible screen after scrolling", async () => {
    ticket.mockResolvedValue("ticket");
    render(<RemoteDesktop sandboxId="lab" node="desk" onAuthExpired={vi.fn()} />);
    const desktop = await screen.findByRole("group", { name: "Remote screen of desk" });
    vi.spyOn(desktop, "getBoundingClientRect").mockReturnValue(new DOMRect(30, 100, 400, 280));
    fireEvent.mouseDown(desktop, { clientX: 60, clientY: 130 });
    expect(clients[0].sendMouseState).toHaveBeenCalledWith(
      { x: 30, y: 30, left: true, middle: false, right: false, up: false, down: false }, true,
    );
  });

  it("opens the relative node route with an encoded one-time ticket and closes on unmount", async () => {
    ticket.mockResolvedValue("example&value");
    const { unmount } = render(
      <RemoteDesktop sandboxId="lab/example" node="d?1" onAuthExpired={vi.fn()} />,
    );
    await waitFor(() => expect(clients[0]?.connect).toHaveBeenCalledWith("ticket=example%26value"));
    expect(tunnels[0].path).toBe("/ws/sandboxes/lab%2Fexample/nodes/d%3F1/desktop");
    act(() => clients[0].onstatechange(Client.State.CONNECTED));
    expect(screen.getByRole("status").textContent).toBe("Desktop connected");
    expect(screen.getByRole("group", { name: "Remote screen of d?1" })).toBeTruthy();
    unmount();
    expect(clients[0].disconnect).toHaveBeenCalledTimes(1);
    expect(stopResize).toHaveBeenCalledTimes(1);
  });

  it("discards a ticket that arrives after the tab closes", async () => {
    let resolveTicket!: (value: string) => void;
    ticket.mockImplementation(() => new Promise((resolve) => { resolveTicket = resolve; }));
    const { unmount } = render(
      <RemoteDesktop sandboxId="lab" node="desk" onAuthExpired={vi.fn()} />,
    );
    await waitFor(() => expect(ticket).toHaveBeenCalledOnce());
    unmount();
    await act(async () => resolveTicket("unused"));
    expect(clients).toHaveLength(0);
  });

  it("frees a failed tunnel and retries with a fresh ticket", async () => {
    ticket.mockResolvedValueOnce("first").mockResolvedValueOnce("second");
    render(<RemoteDesktop sandboxId="lab" node="desk" onAuthExpired={vi.fn()} />);
    await waitFor(() => expect(clients[0]?.connect).toHaveBeenCalledWith("ticket=first"));
    act(() => tunnels[0].onerror());
    expect(screen.getByRole("status").textContent).toBe("Could not open desktop");
    expect(clients[0].disconnect).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(clients[1]?.connect).toHaveBeenCalledWith("ticket=second"));
    expect(ticket).toHaveBeenCalledTimes(2);
  });

  it("uses the page's auth-expired callback when the ticket request returns 401", async () => {
    ticket.mockRejectedValue(new ApiError(401, "expired"));
    const expired = vi.fn();
    render(<RemoteDesktop sandboxId="lab" node="desk" onAuthExpired={expired} />);
    await waitFor(() => expect(expired).toHaveBeenCalledOnce());
    expect(clients).toHaveLength(0);
  });
});
