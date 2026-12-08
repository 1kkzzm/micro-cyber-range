import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WebTerminal from "../components/terminal/WebTerminal";
import LabPage from "../pages/LabPage";

const sandboxActionMutate = vi.hoisted(() => vi.fn());
const runChecksMutate = vi.hoisted(() => vi.fn());
const runChecksReset = vi.hoisted(() => vi.fn());
const lastTerminalClear = vi.hoisted(() => vi.fn());
const lastTermOptions = vi.hoisted(() => ({ fontSize: 13 }));
const noop = vi.hoisted(() => vi.fn());
const LAB_SNAPSHOT = vi.hoisted(() => ({
  sandbox_id: "sb-1",
  scenario_title: "OSPF Defense Lab",
  sandbox_status: "running",
  lifecycle_revision: 1,
  runtime_generation: "gen-1",
  expires_at: new Date(Date.now() + 10 * 60_000).toISOString(),
  nodes: [
    {
      id: "r1",
      label: "r1",
      kind: "router",
      status: "running",
      console: "shell",
      accessible: true,
      interfaces: [{ name: "eth1", ip: "10.0.1.1/24", network: "lan1" }],
    },
  ],
  edges: [],
}));
const CHALLENGES_LIST = vi.hoisted(() => [
  {
    key: "reach",
    title: "Verify routing",
    description: "Ping destination",
    points: 50,
    type: "check",
    solved: false,
    hints: [],
    last_checked_at: "2026-12-08T10:15:30Z",
    last_detail: "Waiting for host route",
  },
]);
const TOPO_STATE = vi.hoisted(() => ({
  data: LAB_SNAPSHOT,
  dataUpdatedAt: 1,
  isError: false,
  error: null,
  refetchSnapshot: noop,
}));
const CHALLENGES_STATE = vi.hoisted(() => ({
  refetch: noop,
  data: CHALLENGES_LIST,
}));
const ALERTS_STATE = vi.hoisted(() => ({ refetch: noop }));
const SUBMIT_STATE = vi.hoisted(() => ({ mutate: noop, data: undefined, error: null }));
const SANDBOX_ACTION_STATE = vi.hoisted(() => ({
  mutate: sandboxActionMutate,
  isPending: false,
  tracking: false,
  error: null,
  operation: undefined,
  trackingError: null,
}));
const RUN_CHECKS_STATE = vi.hoisted(() => ({
  mutate: runChecksMutate,
  isPending: false,
  error: null,
  reset: runChecksReset,
}));

vi.mock("../lib/ws", () => ({
  useSandboxEvents: vi.fn(),
  createReconnectingWs: vi.fn(() => ({
    send: vi.fn(),
    reconnect: vi.fn(),
    dispose: vi.fn(),
  })),
}));

vi.mock("../components/topology/TopologyGraph", () => ({
  default: () => <div data-testid="mock-topology" />,
}));

vi.mock("@xterm/xterm", () => ({
  Terminal: class MockTerminal {
    cols = 80;
    rows = 24;
    options = lastTermOptions;
    clear = lastTerminalClear;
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

vi.mock("../api/hooks", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/hooks")>();
  return {
    ...actual,
    useAlerts: () => ALERTS_STATE,
    useTopology: () => TOPO_STATE,
    useChallenges: () => CHALLENGES_STATE,
    useSubmitChallenge: () => SUBMIT_STATE,
    useSandboxAction: () => SANDBOX_ACTION_STATE,
    useRunChecks: () => RUN_CHECKS_STATE,
  };
});

class MockResizeObserver {
  observe = vi.fn();
  unobserve = vi.fn();
  disconnect = vi.fn();
}

describe("LabPage & WebTerminal UX upgrades", () => {
  beforeEach(() => {
    vi.stubGlobal("ResizeObserver", MockResizeObserver);
    localStorage.clear();
    sandboxActionMutate.mockReset();
    runChecksMutate.mockReset();
    runChecksReset.mockReset();
    lastTerminalClear.mockReset();
    lastTermOptions.fontSize = 13;
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("displays scenario title, <15m TTL warning, Verify checks cooldown, and Reset confirmation", () => {
    vi.useFakeTimers();
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/labs/sb-1"]}>
          <Routes>
            <Route path="/labs/:sandboxId" element={<LabPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(screen.getByRole("heading", { name: "OSPF Defense Lab" })).toBeInTheDocument();
    expect(screen.getByText(/This lab expires in \d+m\./)).toBeInTheDocument();
    expect(screen.getByText("Waiting for host route")).toBeInTheDocument();

    const verifyBtn = screen.getByRole("button", { name: "Verify checks" });
    fireEvent.click(verifyBtn);
    expect(runChecksMutate).toHaveBeenCalledOnce();
    const [, options] = runChecksMutate.mock.calls[0];
    act(() => options.onSuccess());
    expect(screen.getByRole("button", { name: "Wait 10s" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Reset lab" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toBeInTheDocument();
    fireEvent.click(dialog.querySelector("button.btn-danger")!);
    expect(sandboxActionMutate).toHaveBeenCalledWith("reset");
  });

  it("updates WebTerminal font size in localStorage and clears screen on button click", () => {
    render(<WebTerminal sandboxId="sb-1" node="r1" active />);
    fireEvent.click(screen.getByRole("button", { name: "Increase terminal font size (13px)" }));
    expect(screen.getByText("14px")).toBeInTheDocument();
    expect(localStorage.getItem("cyberrange:terminal:fontSize")).toBe("14");
    expect(lastTermOptions.fontSize).toBe(14);

    fireEvent.click(screen.getByRole("button", { name: "Clear terminal r1" }));
    expect(lastTerminalClear).toHaveBeenCalledOnce();
  });
});
