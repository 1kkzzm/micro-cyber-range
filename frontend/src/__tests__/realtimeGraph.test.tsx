import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SandboxEvent, TopologyGraph } from "../api/types";
import {
  MAX_PENDING_NODE_EVENTS,
  applySandboxEvent,
  markSnapshotRequested,
  reconcileSnapshot,
  resetForSandbox,
} from "../lib/sandboxSync";
import { MOCK_GRAPH } from "../mocks/topology";
import LabPage from "../pages/LabPage";
import { useAuth } from "../store/auth";

const apiMock = vi.fn();
let currentTopoState: {
  data: TopologyGraph | undefined;
  dataUpdatedAt: number;
  isError: boolean;
  error: unknown;
  refetch: ReturnType<typeof vi.fn>;
};
let latestStatusOverrides: Record<string, string> = {};

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    api: (...args: unknown[]) => apiMock(...args),
  };
});

vi.mock("../api/hooks", () => ({
  useTopology: () => currentTopoState,
  useChallenges: () => ({ data: [], isError: false, error: null }),
  useSubmitFlag: () => ({ mutate: vi.fn(), data: undefined, error: null }),
  useNodeAction: () => ({ mutate: vi.fn(), error: null }),
}));

vi.mock("../components/topology/TopologyGraph", () => ({
  default: ({
    graph,
    statusOverrides,
    onSelectNode,
  }: {
    graph: TopologyGraph;
    statusOverrides?: Record<string, string>;
    onSelectNode?: (id: string | null) => void;
  }) => {
    latestStatusOverrides = statusOverrides ?? {};
    return (
      <div data-testid="mock-topology" data-r1-status={latestStatusOverrides.r1 ?? ""}>
        {graph.nodes.map((n) => (
          <button key={n.id} type="button" onClick={() => onSelectNode?.(n.id)}>
            select:{n.id}
          </button>
        ))}
      </div>
    );
  },
}));

vi.mock("@xterm/xterm", () => ({
  Terminal: class MockTerminal {
    cols = 80;
    rows = 24;
    focus = vi.fn();
    dispose = vi.fn();
    loadAddon = vi.fn();
    open = vi.fn();
    write = vi.fn();
    writeln = vi.fn();
    onData = vi.fn(() => ({ dispose: vi.fn() }));
    onBinary = vi.fn(() => ({ dispose: vi.fn() }));
  },
}));

vi.mock("@xterm/addon-fit", () => ({
  FitAddon: class MockFitAddon {
    fit = vi.fn();
  },
}));

class MockResizeObserver {
  observe = vi.fn();
  unobserve = vi.fn();
  disconnect = vi.fn();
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
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
    FakeWebSocket.urls.push(url);
  }

  send = vi.fn();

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

function makeGraph(sandboxId: string, overrides: Record<string, string> = {}): TopologyGraph {
  return {
    sandbox_id: sandboxId,
    nodes: MOCK_GRAPH.nodes.map((n) => ({
      ...n,
      status: overrides[n.id] ?? n.status,
    })),
    edges: MOCK_GRAPH.edges,
  };
}

describe("sandboxSync unit", () => {
  it("snapshot chậm không ghi đè event node.status mới hơn và bỏ qua snapshot sai sandbox/seq", () => {
    let state = resetForSandbox("sb-1");
    state = markSnapshotRequested(state, 1_000);

    // WS đẩy node.status trong lúc REST snapshot đang bay
    state = applySandboxEvent(
      state,
      { type: "node.status", node: "r1", status: "running", ts: "2026-11-25T10:00:00.500Z" },
      Date.parse("2026-11-25T10:00:00.520Z"),
    );
    expect(state.statuses.r1).toBe("running");
    expect(state.lastEventLatencyMs).toBe(20);
    expect(state.pendingNodeEvents).toHaveLength(1);

    // Snapshot sai sandbox_id bị bỏ qua
    const ignoredOtherSb = reconcileSnapshot(state, makeGraph("sb-other", { r1: "stopped" }));
    expect(ignoredOtherSb).toBe(state);

    // Snapshot sai seq bị bỏ qua
    const ignoredOldSeq = reconcileSnapshot(state, makeGraph("sb-1", { r1: "stopped" }), { seq: 99 });
    expect(ignoredOldSeq).toBe(state);

    // Snapshot hợp lệ của sb-1 trả chậm với r1: "pending" -> không ghi đè "running"
    state = reconcileSnapshot(state, makeGraph("sb-1", { r1: "pending", h1: "stopped" }), { seq: 1 });
    expect(state.statuses.r1).toBe("running");
    expect(state.statuses.h1).toBe("stopped");
    expect(state.awaitingSnapshot).toBe(false);
    expect(state.pendingNodeEvents).toHaveLength(0);
  });

  it("xử lý provision.step / done / failed, sandbox.destroyed, giới hạn log 100 và resetForSandbox", () => {
    let state = resetForSandbox("sb-1");
    state = applySandboxEvent(state, {
      type: "provision.step",
      step: "creating_networks",
      count: 3,
      ts: "invalid-ts",
    });
    expect(state.provision).toEqual({ phase: "running", step: "creating_networks", count: 3 });
    expect(state.lastEventLatencyMs).not.toBeNull();

    state = applySandboxEvent(state, {
      type: "provision.done",
      seconds: 8.4,
      ts: new Date().toISOString(),
    });
    expect(state.provision).toEqual({ phase: "done", seconds: 8.4 });

    state = applySandboxEvent(state, { type: "provision.failed", ts: new Date().toISOString() });
    expect(state.provision).toEqual({ phase: "failed" });

    state = applySandboxEvent(state, { type: "sandbox.destroyed", ts: new Date().toISOString() });
    expect(state.destroyed).toBe(true);

    for (let i = 0; i < 110; i++) {
      state = applySandboxEvent(state, {
        type: "attack.output",
        run_id: "run-1",
        line: `line-${i}`,
        ts: new Date().toISOString(),
      } as SandboxEvent);
    }
    expect(state.log).toHaveLength(100);

    const reset = resetForSandbox("sb-2");
    expect(reset.sandboxId).toBe("sb-2");
    expect(reset.statuses).toEqual({});
    expect(reset.provision).toEqual({ phase: "idle" });
    expect(reset.log).toEqual([]);
    expect(reset.pendingNodeEvents).toEqual([]);
    expect(reset.destroyed).toBe(false);
  });

  it("giới hạn pendingNodeEvents tối đa MAX_PENDING_NODE_EVENTS và vẫn reconcile trạng thái mới nhất", () => {
    let state = resetForSandbox("sb-1");
    state = markSnapshotRequested(state, 1_000);

    for (let i = 0; i < 520; i++) {
      const status = i === 519 ? "stopped" : i % 2 === 0 ? "running" : "pending";
      state = applySandboxEvent(
        state,
        {
          type: "node.status",
          node: "r1",
          status,
          ts: new Date(1_000 + i).toISOString(),
        },
        1_000 + i,
      );
    }

    expect(state.pendingNodeEvents).toHaveLength(MAX_PENDING_NODE_EVENTS);
    expect(state.pendingNodeEvents[0].tsMs).toBe(1_020);
    expect(state.pendingNodeEvents[MAX_PENDING_NODE_EVENTS - 1].status).toBe("stopped");

    state = reconcileSnapshot(state, makeGraph("sb-1", { r1: "running", h1: "running" }), { seq: 1 });
    expect(state.statuses.r1).toBe("stopped");
    expect(state.statuses.h1).toBe("running");
    expect(state.awaitingSnapshot).toBe(false);
    expect(state.pendingNodeEvents).toHaveLength(0);
  });
});

describe("LabPage realtime graph & provision progress", () => {
  let ticketSeq = 0;

  beforeEach(() => {
    vi.useFakeTimers();
    ticketSeq = 0;
    latestStatusOverrides = {};
    FakeWebSocket.reset();
    apiMock.mockReset();
    apiMock.mockImplementation(async () => {
      ticketSeq += 1;
      return { ticket: `ticket-${ticketSeq}` };
    });
    currentTopoState = {
      data: undefined,
      dataUpdatedAt: 0,
      isError: false,
      error: null,
      refetch: vi.fn().mockResolvedValue(undefined),
    };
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
    vi.stubGlobal("WebSocket", FakeWebSocket);
    vi.stubGlobal("ResizeObserver", MockResizeObserver);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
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

  function renderLab(initialEntry = "/labs/sb-1", tick = 0) {
    const ui = (
      <MemoryRouter initialEntries={[initialEntry]}>
        <div data-tick={tick}>
          <Wrapper />
        </div>
      </MemoryRouter>
    );
    const view = render(ui);
    return {
      ...view,
      refresh: (nextTick: number) =>
        view.rerender(
          <MemoryRouter initialEntries={[initialEntry]}>
            <div data-tick={nextTick}>
              <Wrapper />
            </div>
          </MemoryRouter>,
        ),
    };
  }

  it("snapshot chậm không ghi đè event node.status đến trong lúc đang fetch", async () => {
    const view = renderLab();
    await flushMicrotasks();

    const ws = FakeWebSocket.instances[0];
    await act(async () => {
      ws.triggerOpen();
    });
    expect(currentTopoState.refetch).toHaveBeenCalledTimes(1);

    // Trong lúc REST snapshot chưa về, WS nhận node.status mới hơn
    await act(async () => {
      ws.triggerMessage(
        JSON.stringify({
          type: "node.status",
          node: "r1",
          status: "running",
          ts: new Date().toISOString(),
        }),
      );
    });

    // Sau đó REST snapshot cũ (r1: pending) mới trả về
    currentTopoState = {
      ...currentTopoState,
      data: makeGraph("sb-1", { r1: "pending", h1: "stopped" }),
      dataUpdatedAt: Date.now(),
    };
    view.refresh(1);

    expect(latestStatusOverrides.r1).toBe("running");
    expect(latestStatusOverrides.h1).toBe("stopped");

    // Chọn r1 trên graph -> NodePanel cũng hiển thị running thay vì pending
    fireEvent.click(screen.getByRole("button", { name: "select:r1" }));
    expect(screen.getByText("running")).toBeInTheDocument();
  });

  it("WS reconnect kích hoạt gọi lại refetch snapshot để bù event bị lỡ", async () => {
    const view = renderLab();
    await flushMicrotasks();

    const ws1 = FakeWebSocket.instances[0];
    await act(async () => {
      ws1.triggerOpen();
    });
    expect(currentTopoState.refetch).toHaveBeenCalledTimes(1);

    // Rớt mạng (1011) -> đợi 500ms -> mở WS mới
    await act(async () => {
      ws1.triggerClose(1011, "redis restart");
    });
    await advanceAndFlush(500);

    expect(FakeWebSocket.instances).toHaveLength(2);
    const ws2 = FakeWebSocket.instances[1];
    await act(async () => {
      ws2.triggerOpen();
    });
    expect(currentTopoState.refetch).toHaveBeenCalledTimes(2);

    // Snapshot mới sau reconnect đồng bộ trạng thái node bị lỡ lúc rớt mạng
    currentTopoState = {
      ...currentTopoState,
      data: makeGraph("sb-1", { r1: "stopped", h1: "running" }),
      dataUpdatedAt: Date.now(),
    };
    view.refresh(1);
    expect(latestStatusOverrides.r1).toBe("stopped");
    expect(latestStatusOverrides.h1).toBe("running");
  });

  it("đổi sandboxId xóa sạch state cũ và bỏ qua snapshot muộn mang sandbox_id của sandbox cũ", async () => {
    currentTopoState = {
      ...currentTopoState,
      data: makeGraph("sb-1", { r1: "running" }),
      dataUpdatedAt: 1000,
    };

    renderLab("/labs/sb-1");
    await flushMicrotasks();

    const ws1 = FakeWebSocket.instances[0];
    await act(async () => {
      ws1.triggerOpen();
      ws1.triggerMessage(
        JSON.stringify({
          type: "provision.step",
          step: "booting_nodes",
          count: 2,
          ts: new Date().toISOString(),
        }),
      );
      ws1.triggerMessage(
        JSON.stringify({
          type: "node.status",
          node: "r1",
          status: "error",
          ts: new Date().toISOString(),
        }),
      );
    });

    expect(screen.getByRole("status")).toHaveTextContent("booting_nodes");
    expect(latestStatusOverrides.r1).toBe("error");

    // Đổi sang sb-2 khi topo.data vẫn còn snapshot của sb-1 (hoặc trả muộn từ sb-1)
    fireEvent.click(screen.getByRole("button", { name: "go-sb-2" }));
    await flushMicrotasks();

    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    // Snapshot của sb-1 không được ghi vào state của sb-2
    expect(latestStatusOverrides.r1).toBeUndefined();
    expect(FakeWebSocket.urls[1]).toContain("/ws/sandboxes/sb-2/events");
  });

  it("hiển thị tiến độ provision.step -> provision.done và provision.failed", async () => {
    currentTopoState = {
      ...currentTopoState,
      data: makeGraph("sb-1"),
      dataUpdatedAt: 1000,
    };
    renderLab();
    await flushMicrotasks();

    const ws = FakeWebSocket.instances[0];
    await act(async () => {
      ws.triggerOpen();
      ws.triggerMessage(
        JSON.stringify({
          type: "provision.step",
          step: "wiring_veth",
          count: 4,
          ts: new Date().toISOString(),
        }),
      );
    });
    expect(screen.getByRole("status")).toHaveTextContent("wiring_veth");
    expect(screen.getByRole("status")).toHaveTextContent("4");

    await act(async () => {
      ws.triggerMessage(
        JSON.stringify({
          type: "provision.done",
          seconds: 6.2,
          ts: new Date().toISOString(),
        }),
      );
    });
    expect(screen.getByRole("status")).toHaveTextContent("6.2s");

    await act(async () => {
      ws.triggerMessage(
        JSON.stringify({
          type: "provision.failed",
          ts: new Date().toISOString(),
        }),
      );
    });
    expect(screen.getByRole("status")).toHaveTextContent(/thất bại/i);
  });

  it("NodePanel cập nhật badge trạng thái tức thời theo event node.status từ WS", async () => {
    currentTopoState = {
      ...currentTopoState,
      data: makeGraph("sb-1", { r1: "pending" }),
      dataUpdatedAt: 1000,
    };
    renderLab();
    await flushMicrotasks();

    const ws = FakeWebSocket.instances[0];
    await act(async () => {
      ws.triggerOpen();
    });

    fireEvent.click(screen.getByRole("button", { name: "select:r1" }));
    expect(screen.getByText("pending")).toBeInTheDocument();

    await act(async () => {
      ws.triggerMessage(
        JSON.stringify({
          type: "node.status",
          node: "r1",
          status: "running",
          ts: new Date().toISOString(),
        }),
      );
    });
    expect(screen.getByText("running")).toBeInTheDocument();
    expect(screen.queryByText("pending")).not.toBeInTheDocument();
  });
});
