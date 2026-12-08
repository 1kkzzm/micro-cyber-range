import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TopologyGraph } from "../api/types";
import {
  MAX_PENDING_NODES,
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
  refetchSnapshot: ReturnType<typeof vi.fn>;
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
    options = { fontSize: 13 };
    clear = vi.fn();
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
  it("chỉ giữ tiến độ mới nhất giữa hai lượt reset cùng sandbox", () => {
    const running = {
      ...makeGraph("sb-1", { r1: "running" }),
      sandbox_status: "running" as const,
      lifecycle_revision: 3,
      runtime_generation: "first",
      provision_seconds: 1,
    };
    let state = reconcileSnapshot(resetForSandbox("sb-1"), running);
    const reset = { ...running, sandbox_status: "resetting" as const, lifecycle_revision: 5 };
    state = reconcileSnapshot(state, reset);
    state = applySandboxEvent(state, {
      type: "provision.step", step: "interfaces", step_order: 2, lifecycle_revision: 5, ts: "older-clock",
    });
    const lateStep = {
      type: "provision.step" as const, step: "networks", step_order: 1, lifecycle_revision: 5, ts: "newer-clock",
    };
    expect(applySandboxEvent(state, lateStep)).toBe(state);
    expect(reconcileSnapshot(state, running)).toBe(state);
    expect(reconcileSnapshot(state, reset).provision.step).toBe("interfaces");

    state = reconcileSnapshot(state, {
      ...running, lifecycle_revision: 6, runtime_generation: "second",
    });
    expect(state.runtimeGeneration).toBe("second");
    expect(state.provision).toEqual({ phase: "done", seconds: 1 });
    expect(applySandboxEvent(state, {
      type: "node.status", node: "r1", status: "stopped", lifecycle_revision: 5, ts: "later-arrival",
    })).toBe(state);
    expect(applySandboxEvent(state, lateStep)).toBe(state);
    expect(state.statuses.r1).toBe("running");
  });

  it.each(["vnc", "ssh", "rdp"])("closes %s tabs when a node stops", (console) => {
    const node = { ...MOCK_GRAPH.nodes[0], kind: "desktop", console, status: "running" };
    const graph: TopologyGraph = { ...MOCK_GRAPH, nodes: [node] };
    const running = reconcileSnapshot(resetForSandbox("sb-1"), graph);
    const fromEvent = applySandboxEvent(running, {
      type: "node.status", node: node.id, status: "stopped", ts: new Date().toISOString(),
    });
    const fromSnapshot = reconcileSnapshot(running, { ...graph, nodes: [{ ...node, status: "stopped" }] });
    expect(fromEvent.desktopEpochs.get(node.id)).toBe(1);
    expect(fromSnapshot.desktopEpochs.get(node.id)).toBe(1);
  });

  it("snapshot chậm không ghi đè trạng thái nhận trong lúc fetch và bỏ qua sandbox khác", () => {
    let state = resetForSandbox("sb-1");
    state = markSnapshotRequested(state);

    state = applySandboxEvent(state, {
      type: "node.status",
      node: "r1",
      status: "running",
      ts: "2026-11-25T10:00:00.500Z",
    });
    expect(state.statuses.r1).toBe("running");
    expect(state.pendingNodeStatuses?.size).toBe(1);

    // Snapshot sai sandbox_id bị bỏ qua
    const ignoredOtherSb = reconcileSnapshot(state, makeGraph("sb-other", { r1: "stopped" }));
    expect(ignoredOtherSb).toBe(state);

    state = reconcileSnapshot(state, makeGraph("sb-1", { r1: "pending", h1: "stopped" }));
    expect(state.statuses.r1).toBe("running");
    expect(state.statuses.h1).toBe("stopped");
    expect(state.pendingNodeStatuses).toBeNull();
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
        type: "check.result",
        challenge: `fixture-${i}`,
        passed: true,
        ts: new Date().toISOString(),
      });
    }
    expect(state.log).toHaveLength(100);

    const reset = resetForSandbox("sb-2");
    expect(reset.sandboxId).toBe("sb-2");
    expect(reset.statuses).toEqual({});
    expect(reset.provision).toEqual({ phase: "idle" });
    expect(reset.log).toEqual([]);
    expect(reset.pendingNodeStatuses?.size).toBe(0);
    expect(reset.destroyed).toBe(false);
  });

  it("event trùng của một node giữ trạng thái đệm của node khác", () => {
    let state = markSnapshotRequested(resetForSandbox("sb-1"));
    state = applySandboxEvent(state, {
      type: "node.status", node: "h1", status: "stopped", ts: "2026-11-25T10:00:00Z",
    });
    for (let i = 0; i < MAX_PENDING_NODES + 1; i++) {
      state = applySandboxEvent(state, {
        type: "node.status", node: "r1", status: "running", ts: "2026-11-25T10:00:00Z",
      });
    }

    expect(state.pendingNodeStatuses?.size).toBe(2);
    // Timestamp ở payload có thể lệch. Fixture áp trạng thái theo thứ tự nhận.
    state = applySandboxEvent(state, {
      type: "node.status", node: "r1", status: "stopped", ts: "2026-11-25T09:00:00Z",
    });
    state = reconcileSnapshot(state, makeGraph("sb-1", { r1: "running", h1: "running" }));
    expect(state.statuses.r1).toBe("stopped");
    expect(state.statuses.h1).toBe("stopped");
    expect(state.pendingNodeStatuses).toBeNull();
  });

  it("giới hạn số node chờ trong snapshot", () => {
    let state = resetForSandbox("sb-1");
    for (let i = 0; i <= MAX_PENDING_NODES; i++) {
      state = applySandboxEvent(state, {
        type: "node.status", node: `node-${i}`, status: "running", ts: "fixture",
      });
    }
    expect(state.pendingNodeStatuses?.size).toBe(MAX_PENDING_NODES);
    expect(state.pendingNodeStatuses?.has("node-0")).toBe(false);
  });
});

it("refresh topology bỏ kết quả request cũ chưa có cache khi reconnect", async () => {
  const { useTopology } = await vi.importActual<typeof import("../api/hooks")>("../api/hooks");
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  let resolveOld: (graph: TopologyGraph) => void = () => {
    throw new Error("Promise chưa khởi tạo");
  };
  const old = new Promise<TopologyGraph>((resolve) => {
    resolveOld = resolve;
  });
  const fresh = makeGraph("sb-1", { r1: "running" });
  apiMock.mockReset();
  apiMock.mockReturnValueOnce(old).mockResolvedValueOnce(fresh);
  const { result, unmount } = renderHook(() => useTopology("sb-1"), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    ),
  });
  try {
    await waitFor(() => expect(apiMock).toHaveBeenCalledTimes(1));
    await act(async () => { await result.current.refetchSnapshot(); });
    await waitFor(() => expect(result.current.data).toEqual(fresh));
    await act(async () => { resolveOld(makeGraph("sb-1", { r1: "stopped" })); });
    expect(apiMock).toHaveBeenCalledTimes(2);
    expect(qc.getQueryData(["topology", "sb-1"])).toEqual(fresh);
  } finally {
    unmount();
    qc.clear();
  }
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
      refetchSnapshot: vi.fn().mockResolvedValue(undefined),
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
      ws.triggerMessage('{"type":"stream.ready"}');
    });
    expect(currentTopoState.refetchSnapshot).toHaveBeenCalledTimes(1);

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
    expect(new URL(ws1.url).searchParams.get("stream_ready")).toBe("true");
    expect(currentTopoState.refetchSnapshot).not.toHaveBeenCalled();
    act(() => ws1.triggerMessage('{"type":"stream.ready"}'));
    expect(currentTopoState.refetchSnapshot).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("stream.ready")).not.toBeInTheDocument();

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
    expect(currentTopoState.refetchSnapshot).toHaveBeenCalledTimes(1);
    act(() => ws2.triggerMessage('{"type":"stream.ready"}'));
    expect(currentTopoState.refetchSnapshot).toHaveBeenCalledTimes(2);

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

  it("closes a console when the reconnect snapshot shows a missed destroy", async () => {
    currentTopoState.data = makeGraph("sb-1", { r1: "running" });
    const view = renderLab();
    await flushMicrotasks();
    const events = FakeWebSocket.instances[0];
    fireEvent.click(screen.getByRole("button", { name: "select:r1" }));
    fireEvent.click(screen.getByRole("button", { name: /Shell/ }));
    await flushMicrotasks();
    const terminal = FakeWebSocket.instances[1];
    expect(screen.getByRole("button", { name: "Close terminal r1" })).toBeInTheDocument();

    act(() => {
      events.triggerClose(1011);
      terminal.triggerClose(1011);
    });
    await advanceAndFlush(500);
    const reconnected = FakeWebSocket.instances.filter((socket) => socket.url.includes("/events")).at(-1)!;
    act(() => {
      reconnected.triggerOpen();
      reconnected.triggerMessage('{"type":"stream.ready"}');
      reconnected.triggerMessage('{"type":"node.status","node":"r1","status":"running"}');
    });
    currentTopoState = {
      ...currentTopoState,
      data: { ...makeGraph("sb-1", { r1: "stopped" }), sandbox_status: "destroyed" },
      dataUpdatedAt: Date.now(),
    };
    view.refresh(1);
    expect(screen.getByText("Sandbox was destroyed")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Shell/ })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Close terminal r1" })).not.toBeInTheDocument();
    expect(latestStatusOverrides.r1).toBe("stopped");
    act(() => reconnected.triggerMessage('{"type":"node.status","node":"r1","status":"running"}'));
    currentTopoState = {
      ...currentTopoState,
      data: { ...makeGraph("sb-1", { r1: "running" }), sandbox_status: "running" },
      dataUpdatedAt: Date.now(),
    };
    view.refresh(2);
    expect(latestStatusOverrides.r1).toBe("stopped");
    expect(screen.getByRole("button", { name: /Shell/ })).toBeDisabled();
    const issued = apiMock.mock.calls.length;
    await advanceAndFlush(20_000);
    expect(apiMock).toHaveBeenCalledTimes(issued);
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
    expect(screen.queryByTestId("mock-topology")).not.toBeInTheDocument();
    expect(FakeWebSocket.urls[1]).toContain("/ws/sandboxes/sb-2/events");
  });

  it("bỏ qua frame realtime sai định dạng và vẫn cập nhật node trên cùng socket", async () => {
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
      for (const frame of ["{", "null", "42", "[]", "{}", '{"type":42}', '{"type":" "}', new ArrayBuffer(0)]) {
        ws.triggerMessage(frame);
      }
    });
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
    expect(latestStatusOverrides.r1).toBe("pending");

    await act(async () => {
      ws.triggerMessage('{"type":"node.status","node":"r1","status":"running","ts":"fixture"}');
    });
    expect(latestStatusOverrides.r1).toBe("running");
    expect(screen.getByRole("listitem")).toHaveTextContent("node.status r1 running");
    expect(FakeWebSocket.instances).toHaveLength(1);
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
    expect(screen.getByRole("status")).toHaveTextContent(/failed/i);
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
