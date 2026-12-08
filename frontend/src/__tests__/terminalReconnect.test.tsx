import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { SandboxEvent } from "../api/types";
import WebTerminal from "../components/terminal/WebTerminal";
import { MAX_AUTH_RETRIES, STABLE_CONNECTION_MS, useSandboxEvents, WS_CLOSE } from "../lib/ws";
import { MOCK_GRAPH } from "../mocks/topology";
import LabPage from "../pages/LabPage";
import { useAuth } from "../store/auth";

const apiMock = vi.fn();

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    api: (...args: unknown[]) => apiMock(...args),
  };
});

vi.mock("../api/hooks", () => ({
  useTopology: () => ({
    data: MOCK_GRAPH,
    isError: false,
    error: null,
    refetchSnapshot: vi.fn().mockResolvedValue(undefined),
  }),
  useAlerts: () => ({ refetch: vi.fn() }),
  useChallenges: () => ({ data: [], isError: false, error: null, refetch: vi.fn() }),
  useSubmitChallenge: () => ({ mutate: vi.fn(), data: undefined, error: null }),
  useNodeAction: () => ({ mutate: vi.fn(), error: null }),
  useSandboxAction: () => ({ mutate: vi.fn(), isPending: false, tracking: false, error: null }),
  useRunChecks: () => ({ mutate: vi.fn(), isPending: false, error: null, reset: vi.fn() }),
}));

vi.mock("../components/topology/TopologyGraph", () => ({
  default: ({
    graph,
    onSelectNode,
  }: {
    graph: typeof MOCK_GRAPH;
    onSelectNode?: (id: string | null) => void;
  }) => (
    <div data-testid="mock-topology">
      {graph.nodes.map((n) => (
        <button key={n.id} type="button" onClick={() => onSelectNode?.(n.id)}>
          select:{n.id}
        </button>
      ))}
    </div>
  ),
}));

interface MockTermRecord {
  cols: number;
  rows: number;
  writes: string[];
  focus: ReturnType<typeof vi.fn>;
  dispose: ReturnType<typeof vi.fn>;
}

const xtermInstances: MockTermRecord[] = [];
const fitInstances: Array<{ fit: ReturnType<typeof vi.fn> }> = [];
const resizeCallbacks: Array<() => void> = [];

vi.mock("@xterm/xterm", () => ({
  Terminal: class MockTerminal {
    cols = 80;
    rows = 24;
    options = { fontSize: 13 };
    writes: string[] = [];
    clear = vi.fn();
    focus = vi.fn();
    dispose = vi.fn();
    loadAddon = vi.fn();
    open = vi.fn();
    write = vi.fn((d: string | Uint8Array) => {
      this.writes.push(typeof d === "string" ? d : new TextDecoder().decode(d));
    });
    writeln = vi.fn((d: string) => {
      this.writes.push(`${d}\n`);
    });
    onData = vi.fn(() => ({ dispose: vi.fn() }));
    onBinary = vi.fn(() => ({ dispose: vi.fn() }));
    constructor() {
      xtermInstances.push(this);
    }
  },
}));

vi.mock("@xterm/addon-fit", () => ({
  FitAddon: class MockFitAddon {
    fit = vi.fn();
    constructor() {
      fitInstances.push(this);
    }
  },
}));

class MockResizeObserver {
  private cb: () => void;
  constructor(cb: () => void) {
    this.cb = cb;
    resizeCallbacks.push(cb);
  }
  observe = vi.fn();
  unobserve = vi.fn();
  disconnect = vi.fn();
  trigger() {
    this.cb();
  }
}

class FakeWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  static instances: FakeWebSocket[] = [];
  static urls: string[] = [];

  readyState = FakeWebSocket.CONNECTING;
  binaryType: BinaryType = "blob";
  url: string;
  sent: Array<string | Uint8Array | ArrayBufferLike | Blob | ArrayBufferView> = [];
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
    FakeWebSocket.urls.push(url);
  }

  send(data: string | Uint8Array | ArrayBufferLike | Blob | ArrayBufferView) {
    this.sent.push(data);
  }

  close(code = 1000, reason = "") {
    if (this.readyState === FakeWebSocket.CLOSED) return;
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code, reason } as CloseEvent);
  }

  triggerOpen() {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.(new Event("open"));
  }

  triggerMessage(data: unknown) {
    this.onmessage?.({ data } as MessageEvent);
  }

  triggerClose(code: number, reason = "") {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code, reason } as CloseEvent);
  }

  static openCount() {
    return FakeWebSocket.instances.filter((s) => s.readyState !== FakeWebSocket.CLOSED).length;
  }

  static reset() {
    FakeWebSocket.instances = [];
    FakeWebSocket.urls = [];
  }
}

async function flushMicrotasks() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

async function advanceAndFlush(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("WebTerminal & ws reconnect", () => {
  let ticketSeq = 0;

  beforeEach(() => {
    vi.useFakeTimers();
    ticketSeq = 0;
    FakeWebSocket.reset();
    xtermInstances.length = 0;
    fitInstances.length = 0;
    resizeCallbacks.length = 0;
    apiMock.mockReset();
    apiMock.mockImplementation(async () => {
      ticketSeq += 1;
      return { ticket: `ticket-${ticketSeq}` };
    });
    vi.stubGlobal("WebSocket", FakeWebSocket);
    vi.stubGlobal("ResizeObserver", MockResizeObserver);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("4401 (kể cả onopen chạy trước onclose) chỉ retry tối đa MAX_AUTH_RETRIES lần với vé mới rồi dừng hẳn", async () => {
    render(<WebTerminal sandboxId="sb-1" node="h1" />);
    await flushMicrotasks();

    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(FakeWebSocket.urls[0]).toContain("ticket=ticket-1");

    // Backend accept() rồi mới close(4401) trong vòng vài ms
    for (let i = 0; i < MAX_AUTH_RETRIES; i++) {
      const sock = FakeWebSocket.instances[i];
      await act(async () => {
        sock.triggerOpen();
        sock.triggerClose(WS_CLOSE.UNAUTHORIZED, "invalid ticket");
      });
      expect(screen.getByText("Reconnecting…")).toBeInTheDocument();
      // Backoff: 500, 1000, 2000...
      await advanceAndFlush(500 * 2 ** i);
      expect(FakeWebSocket.instances).toHaveLength(i + 2);
      expect(FakeWebSocket.urls[i + 1]).toContain(`ticket=ticket-${i + 2}`);
    }

    // Lần thứ MAX_AUTH_RETRIES + 1 bị 4401 -> dừng hẳn, không lặp vô hạn
    const lastSock = FakeWebSocket.instances[MAX_AUTH_RETRIES];
    await act(async () => {
      lastSock.triggerOpen();
      lastSock.triggerClose(WS_CLOSE.UNAUTHORIZED, "invalid ticket");
    });

    expect(screen.getByText("Session expired")).toBeInTheDocument();
    const reconnectBtn = screen.getByRole("button", { name: "Reconnect" });
    expect(reconnectBtn).toBeInTheDocument();

    await advanceAndFlush(60_000);
    expect(FakeWebSocket.instances).toHaveLength(MAX_AUTH_RETRIES + 1);

    // Nút "Reconnect" chủ động mở phiên mới với vé mới
    fireEvent.click(reconnectBtn);
    await flushMicrotasks();
    expect(FakeWebSocket.instances).toHaveLength(MAX_AUTH_RETRIES + 2);
    expect(FakeWebSocket.urls[MAX_AUTH_RETRIES + 1]).toContain(`ticket=ticket-${MAX_AUTH_RETRIES + 2}`);
  });

  it("4403 và 4404 dừng reconnect ngay lập tức", async () => {
    const first = render(<WebTerminal sandboxId="sb-1" node="ids" />);
    await flushMicrotasks();

    await act(async () => {
      FakeWebSocket.instances[0].triggerOpen();
      FakeWebSocket.instances[0].triggerClose(WS_CLOSE.FORBIDDEN, "forbidden");
    });
    expect(screen.getByText("Forbidden")).toBeInTheDocument();
    await advanceAndFlush(30_000);
    expect(FakeWebSocket.instances).toHaveLength(1);
    first.unmount();

    FakeWebSocket.reset();
    render(<WebTerminal sandboxId="sb-1" node="missing" />);
    await flushMicrotasks();

    await act(async () => {
      FakeWebSocket.instances[0].triggerOpen();
      FakeWebSocket.instances[0].triggerClose(WS_CLOSE.NOT_FOUND, "not found");
    });
    expect(screen.getByText("No terminal")).toBeInTheDocument();
    await advanceAndFlush(30_000);
    expect(FakeWebSocket.instances).toHaveLength(1);
  });

  it("4409 dùng backoff dài (>= 5s) và nodeStatus chuyển sang running thì kết nối lại ngay", async () => {
    const { rerender } = render(<WebTerminal sandboxId="sb-1" node="h1" nodeStatus="stopped" />);
    await flushMicrotasks();

    await act(async () => {
      FakeWebSocket.instances[0].triggerOpen();
      FakeWebSocket.instances[0].triggerClose(WS_CLOSE.NOT_RUNNING, "container stopped");
    });

    expect(screen.getByText("Node not running")).toBeInTheDocument();
    // Dưới 5s chưa được reconnect
    await advanceAndFlush(4_500);
    expect(FakeWebSocket.instances).toHaveLength(1);

    // Đủ 5s mới reconnect tự động
    await advanceAndFlush(500);
    expect(FakeWebSocket.instances).toHaveLength(2);
    expect(FakeWebSocket.urls[1]).toContain("ticket=ticket-2");

    // Lại nhận 4409 -> lên lịch backoff dài tiếp theo (10s)
    await act(async () => {
      FakeWebSocket.instances[1].triggerOpen();
      FakeWebSocket.instances[1].triggerClose(WS_CLOSE.NOT_RUNNING, "container stopped");
    });
    expect(screen.getByText("Node not running")).toBeInTheDocument();

    // Khi nodeStatus chuyển sang running -> hủy timer backoff dài và kết nối lại ngay
    rerender(<WebTerminal sandboxId="sb-1" node="h1" nodeStatus="running" />);
    await flushMicrotasks();
    expect(FakeWebSocket.instances).toHaveLength(3);
    expect(FakeWebSocket.urls[2]).toContain("ticket=ticket-3");

    // Timer 10s cũ đã bị hủy, qua 15s không tạo thêm socket dư
    await act(async () => {
      FakeWebSocket.instances[2].triggerOpen();
    });
    await advanceAndFlush(15_000);
    expect(FakeWebSocket.instances).toHaveLength(3);
  });

  it("wsUrl trả ApiError(401) gọi onAuthExpired và dừng; ApiError(503) và lỗi mạng retry theo backoff", async () => {
    const onAuthExpired = vi.fn();
    apiMock.mockRejectedValueOnce(new ApiError(401, "expired"));

    const first = render(<WebTerminal sandboxId="sb-1" node="h1" onAuthExpired={onAuthExpired} />);
    await flushMicrotasks();

    expect(onAuthExpired).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Session expired")).toBeInTheDocument();
    expect(FakeWebSocket.instances).toHaveLength(0);
    await advanceAndFlush(30_000);
    expect(apiMock).toHaveBeenCalledTimes(1);
    first.unmount();

    // 503 -> retry sau 500ms, lỗi mạng -> retry sau 1000ms, lần 3 thành công
    apiMock.mockReset();
    apiMock
      .mockRejectedValueOnce(new ApiError(503, "redis down"))
      .mockRejectedValueOnce(new TypeError("network error"))
      .mockResolvedValueOnce({ ticket: "ticket-ok" });

    render(<WebTerminal sandboxId="sb-1" node="h1" onAuthExpired={onAuthExpired} />);
    await flushMicrotasks();
    expect(screen.getByText("Reconnecting…")).toBeInTheDocument();
    expect(apiMock).toHaveBeenCalledTimes(1);

    await advanceAndFlush(500);
    expect(apiMock).toHaveBeenCalledTimes(2);
    expect(FakeWebSocket.instances).toHaveLength(0);

    await advanceAndFlush(1_000);
    expect(apiMock).toHaveBeenCalledTimes(3);
    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(FakeWebSocket.urls[0]).toContain("ticket=ticket-ok");
  });

  it("1011 và 1006 retry theo backoff và kết nối lại thành công với vé mới", async () => {
    render(<WebTerminal sandboxId="sb-1" node="r1" />);
    await flushMicrotasks();

    await act(async () => {
      FakeWebSocket.instances[0].triggerOpen();
    });
    expect(screen.getByText("Connected")).toBeInTheDocument();

    // Đứt kết nối với 1011 trước STABLE_CONNECTION_MS
    await act(async () => {
      FakeWebSocket.instances[0].triggerClose(1011, "server error");
    });
    expect(screen.getByText("Reconnecting…")).toBeInTheDocument();

    await advanceAndFlush(500);
    expect(FakeWebSocket.instances).toHaveLength(2);
    expect(FakeWebSocket.urls[1]).toContain("ticket=ticket-2");

    // Lần này đứt với 1006
    await act(async () => {
      FakeWebSocket.instances[1].triggerClose(1006, "");
    });
    await advanceAndFlush(1_000);
    expect(FakeWebSocket.instances).toHaveLength(3);
    expect(FakeWebSocket.urls[2]).toContain("ticket=ticket-3");

    // Kết nối thành công và giữ ổn định qua STABLE_CONNECTION_MS
    await act(async () => {
      FakeWebSocket.instances[2].triggerOpen();
    });
    expect(screen.getByText("Connected")).toBeInTheDocument();
    await advanceAndFlush(STABLE_CONNECTION_MS);
    expect(FakeWebSocket.openCount()).toBe(1);
  });

  it("không fit/resize khi tab hidden và fit + resize + focus khi chuyển sang active", async () => {
    const { rerender } = render(<WebTerminal sandboxId="sb-1" node="h1" active={false} />);
    await flushMicrotasks();

    await act(async () => {
      FakeWebSocket.instances[0].triggerOpen();
    });
    expect(fitInstances[0].fit).not.toHaveBeenCalled();
    expect(xtermInstances[0].focus).not.toHaveBeenCalled();
    expect(FakeWebSocket.instances[0].sent).toHaveLength(0);

    // ResizeObserver khi hidden không được gọi fit hoặc gửi resize
    resizeCallbacks.forEach((cb) => cb());
    expect(fitInstances[0].fit).not.toHaveBeenCalled();
    expect(FakeWebSocket.instances[0].sent).toHaveLength(0);

    // Chuyển sang active -> fit + sendResize + focus
    rerender(<WebTerminal sandboxId="sb-1" node="h1" active={true} />);
    expect(fitInstances[0].fit).toHaveBeenCalledTimes(1);
    expect(xtermInstances[0].focus).toHaveBeenCalledTimes(1);
    expect(FakeWebSocket.instances[0].sent).toEqual([
      JSON.stringify({ type: "resize", cols: 80, rows: 24 }),
    ]);
  });

  it("unmount khi wsUrl chưa resolve không mở socket hoặc để timer chạy tiếp sau khi resolve", async () => {
    let resolveTicket!: (v: { ticket: string }) => void;
    apiMock.mockImplementationOnce(
      () =>
        new Promise<{ ticket: string }>((res) => {
          resolveTicket = res;
        }),
    );

    const { unmount } = render(<WebTerminal sandboxId="sb-1" node="h1" />);
    expect(apiMock).toHaveBeenCalledTimes(1);

    unmount();

    await act(async () => {
      resolveTicket({ ticket: "late-ticket" });
      await Promise.resolve();
    });
    await advanceAndFlush(30_000);

    expect(FakeWebSocket.instances).toHaveLength(0);
    expect(FakeWebSocket.openCount()).toBe(0);
    expect(apiMock).toHaveBeenCalledTimes(1);
  });

  it("useSandboxEvents xử lý 4401/4403/1011 và cleanup khi unmount hoặc đổi sandboxId", async () => {
    const events: SandboxEvent[] = [];
    const states: string[] = [];
    const onAuthExpired = vi.fn();

    const { rerender, unmount } = renderHook(
      ({ sbId }: { sbId: string }) =>
        useSandboxEvents(sbId, (e) => events.push(e), {
          onAuthExpired,
          onStateChange: (s) => states.push(s.kind),
        }),
      { initialProps: { sbId: "sb-1" } },
    );
    await flushMicrotasks();

    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(FakeWebSocket.urls[0]).toContain("/ws/sandboxes/sb-1/events?ticket=ticket-1");

    // 1011 -> reconnect với vé mới
    await act(async () => {
      FakeWebSocket.instances[0].triggerOpen();
      FakeWebSocket.instances[0].triggerClose(1011, "redis lost");
    });
    await advanceAndFlush(500);
    expect(FakeWebSocket.instances).toHaveLength(2);
    expect(FakeWebSocket.urls[1]).toContain("ticket=ticket-2");

    // Nhận message thật -> reset attempt/authRetries và forward event
    await act(async () => {
      FakeWebSocket.instances[1].triggerOpen();
      FakeWebSocket.instances[1].triggerMessage(
        JSON.stringify({ type: "node.status", node: "h1", status: "running", ts: "2026-01-01T00:00:00Z" }),
      );
    });
    expect(events).toHaveLength(1);
    expect(events[0]).toMatchObject({ type: "node.status", node: "h1", status: "running" });

    // Đổi sandboxId -> đóng socket cũ, mở socket mới cho sb-2
    rerender({ sbId: "sb-2" });
    await flushMicrotasks();
    expect(FakeWebSocket.instances[1].readyState).toBe(FakeWebSocket.CLOSED);
    expect(FakeWebSocket.instances).toHaveLength(3);
    expect(FakeWebSocket.urls[2]).toContain("/ws/sandboxes/sb-2/events?ticket=ticket-3");
    expect(FakeWebSocket.openCount()).toBe(1);

    // 4401 tới MAX_AUTH_RETRIES rồi dừng hẳn
    for (let i = 0; i < MAX_AUTH_RETRIES; i++) {
      const sock = FakeWebSocket.instances[FakeWebSocket.instances.length - 1];
      await act(async () => {
        sock.triggerOpen();
        sock.triggerClose(WS_CLOSE.UNAUTHORIZED, "expired");
      });
      await advanceAndFlush(500 * 2 ** i);
    }
    const final4401 = FakeWebSocket.instances[FakeWebSocket.instances.length - 1];
    await act(async () => {
      final4401.triggerOpen();
      final4401.triggerClose(WS_CLOSE.UNAUTHORIZED, "expired");
    });
    expect(states[states.length - 1]).toBe("unauthorized");

    // Đổi sang sb-3, nhận 4403 -> dừng ngay
    rerender({ sbId: "sb-3" });
    await flushMicrotasks();
    const sb3Sock = FakeWebSocket.instances[FakeWebSocket.instances.length - 1];
    await act(async () => {
      sb3Sock.triggerOpen();
      sb3Sock.triggerClose(WS_CLOSE.FORBIDDEN, "no access");
    });
    expect(states[states.length - 1]).toBe("forbidden");
    await advanceAndFlush(20_000);

    // Đổi sang "" (rỗng) và unmount -> không kết nối và không còn socket mở
    rerender({ sbId: "" });
    await flushMicrotasks();
    unmount();
    expect(FakeWebSocket.openCount()).toBe(0);
  });

  it("LabPage đóng terminal và hủy retry khi nhận sự kiện sandbox đã bị hủy", async () => {
    render(
      <MemoryRouter initialEntries={["/labs/sb-1"]}>
        <Routes>
          <Route path="/labs/:sandboxId" element={<LabPage />} />
        </Routes>
      </MemoryRouter>,
    );
    await flushMicrotasks();
    for (const node of ["r1", "h1"]) {
      fireEvent.click(screen.getByRole("button", { name: `select:${node}` }));
      fireEvent.click(screen.getByRole("button", { name: "Shell" }));
      await flushMicrotasks();
    }
    const [events, connected, reconnecting] = FakeWebSocket.instances;
    await act(async () => {
      events.triggerOpen();
      connected.triggerOpen();
      reconnecting.triggerOpen();
      reconnecting.triggerClose(1011, "server error");
    });
    expect(screen.getByText("Reconnecting…")).toBeInTheDocument();
    const ticketCount = apiMock.mock.calls.length;

    await act(async () => {
      events.triggerMessage(JSON.stringify({
        type: "sandbox.destroyed",
        ts: "2026-01-01T00:00:00Z",
      }));
    });

    expect(screen.getByText("Sandbox was destroyed")).toBeInTheDocument();
    expect(connected.readyState).toBe(FakeWebSocket.CLOSED);
    expect(xtermInstances.map((term) => term.dispose.mock.calls.length)).toEqual([1, 1]);
    expect(screen.queryByRole("button", { name: /^Close terminal/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Shell" })).toBeDisabled();
    await advanceAndFlush(15_000);
    expect(FakeWebSocket.instances).toHaveLength(3);
    expect(FakeWebSocket.openCount()).toBe(1);
    expect(apiMock).toHaveBeenCalledTimes(ticketCount);
  });

  it("LabPage: mở 3 tab, đổi tab giữ mounted 3 phiên, đóng tab chuyển sang tab kế cận và đóng hẳn socket", async () => {
    useAuth.setState({
      user: {
        id: "u1",
        username: "sv01",
        email: "sv01@example.com",
        full_name: "Sinh viên 01",
        role: "student",
        is_active: true,
        created_at: "2026-01-01T00:00:00Z",
      },
    });

    function Wrapper() {
      const navigate = useNavigate();
      return (
        <div>
          <button type="button" onClick={() => navigate("/labs/sb-2")}>
            go-sb-2
          </button>
          <Routes>
            <Route path="/labs/:sandboxId" element={<LabPage />} />
            <Route path="/login" element={<div>Login Page</div>} />
          </Routes>
        </div>
      );
    }

    render(
      <MemoryRouter initialEntries={["/labs/sb-1"]}>
        <Wrapper />
      </MemoryRouter>,
    );
    await flushMicrotasks();

    // 1 socket cho useSandboxEvents
    expect(FakeWebSocket.urls.filter((u) => u.includes("/events"))).toHaveLength(1);

    const openNodeShell = async (nodeId: string) => {
      fireEvent.click(screen.getByRole("button", { name: `select:${nodeId}` }));
      fireEvent.click(screen.getByRole("button", { name: /Shell/ }));
      await flushMicrotasks();
    };

    // Mở 3 tab: r1, h1, r2
    await openNodeShell("r1");
    await openNodeShell("h1");
    await openNodeShell("r2");

    const termSockets = () => FakeWebSocket.instances.filter((s) => s.url.includes("/terminal"));

    expect(termSockets()).toHaveLength(3);
    expect(termSockets().every((s) => s.readyState !== FakeWebSocket.CLOSED)).toBe(true);
    for (const s of termSockets()) {
      await act(async () => {
        s.triggerOpen();
      });
    }

    // Đổi qua lại giữa các tab -> vẫn giữ 3 phiên mở (không đóng socket)
    fireEvent.click(screen.getByRole("button", { name: "r1" }));
    expect(FakeWebSocket.openCount()).toBe(4); // 1 events + 3 terminal
    expect(xtermInstances[0].focus).toHaveBeenCalled();

    const hide = screen.getByRole("button", { name: "Hide consoles" });
    const content = document.getElementById(hide.getAttribute("aria-controls")!);
    expect(content).toBeInTheDocument();
    fireEvent.click(hide);
    expect(screen.getByRole("button", { name: "Show consoles" })).toHaveAttribute("aria-expanded", "false");
    expect(content).not.toBeVisible();
    expect(FakeWebSocket.openCount()).toBe(4);

    fireEvent.click(screen.getByRole("button", { name: "r1" }));
    expect(screen.getByRole("button", { name: "Hide consoles" })).toHaveAttribute("aria-expanded", "true");
    expect(content).toBeVisible();
    expect(termSockets()).toHaveLength(3);
    expect(FakeWebSocket.openCount()).toBe(4);

    // Đóng tab đang active (r1) -> chuyển sang tab kế cận hợp lệ (h1), đóng hẳn socket r1
    const r1Sock = termSockets().find((s) => s.url.includes("/nodes/r1/terminal"))!;
    fireEvent.click(screen.getByRole("button", { name: "Close terminal r1" }));

    expect(r1Sock.readyState).toBe(FakeWebSocket.CLOSED);
    expect(screen.queryByRole("button", { name: "Close terminal r1" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "h1" })).toHaveAttribute("aria-current", "true");

    // Qua nhiều giây không tự reconnect r1
    await advanceAndFlush(15_000);
    expect(termSockets().filter((s) => s.url.includes("/nodes/r1/terminal"))).toHaveLength(1);
    expect(FakeWebSocket.openCount()).toBe(3); // 1 events + 2 terminal (h1, r2)

    // Đóng tab cuối (r2) khi đang active -> chuyển sang tab cuối còn lại (h1)
    fireEvent.click(screen.getByRole("button", { name: "r2" }));
    expect(screen.getByRole("button", { name: "Close terminal r2" }).parentElement).toHaveAttribute(
      "data-active",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "Close terminal r2" }));
    expect(screen.getByRole("button", { name: "Close terminal h1" }).parentElement).toHaveAttribute(
      "data-active",
      "true",
    );
    expect(FakeWebSocket.openCount()).toBe(2); // 1 events + 1 terminal (h1)

    // Đổi sandboxId -> reset tabs & đóng sạch socket cũ
    fireEvent.click(screen.getByRole("button", { name: "go-sb-2" }));
    await flushMicrotasks();
    expect(screen.queryByRole("button", { name: "Close terminal h1" })).not.toBeInTheDocument();
    expect(FakeWebSocket.openCount()).toBe(1); // chỉ còn 1 events socket của sb-2
  });

  it("re-opens a closed shell tab when clicking Shell in NodePanel without disrupting open shells", async () => {
    useAuth.setState({
      user: {
        id: "u1",
        username: "sv01",
        email: "sv01@example.com",
        full_name: "Sinh viên 01",
        role: "student",
        is_active: true,
        created_at: "2026-01-01T00:00:00Z",
      },
    });
    render(
      <MemoryRouter initialEntries={["/labs/sb-reconnect"]}>
        <Routes>
          <Route path="/labs/:sandboxId" element={<LabPage />} />
          <Route path="/login" element={<div>Login Page</div>} />
        </Routes>
      </MemoryRouter>,
    );
    await flushMicrotasks();

    const events = FakeWebSocket.instances[0];
    events.triggerOpen();
    events.triggerMessage({ type: "stream.ready" });
    await flushMicrotasks();

    const openNodeShell = async (nodeId: string) => {
      fireEvent.click(screen.getByRole("button", { name: `select:${nodeId}` }));
      fireEvent.click(screen.getByRole("button", { name: /Shell/ }));
      await flushMicrotasks();
    };

    await openNodeShell("r1");
    await openNodeShell("h1");
    const termSockets = () => FakeWebSocket.instances.filter((s) => s.url.includes("/terminal"));
    expect(termSockets()).toHaveLength(2);
    await act(async () => {
      termSockets()[0].triggerOpen();
      termSockets()[1].triggerOpen();
    });

    // Normal EOF (1000) closes r1 shell tab into "Closed" state.
    const r1First = termSockets().find((s) => s.url.includes("/nodes/r1/terminal"))!;
    await act(async () => {
      r1First.triggerClose(WS_CLOSE.NORMAL, "");
    });
    expect(termSockets()).toHaveLength(2);

    // Clicking Shell on already-open h1 must NOT spawn a duplicate socket.
    await openNodeShell("h1");
    expect(termSockets()).toHaveLength(2);

    // Clicking Shell on closed r1 must trigger reconnect immediately.
    await openNodeShell("r1");
    expect(termSockets().filter((s) => s.url.includes("/nodes/r1/terminal"))).toHaveLength(2);
  });
});
