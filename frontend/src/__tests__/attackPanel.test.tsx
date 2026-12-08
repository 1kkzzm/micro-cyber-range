import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { AttackRun, SandboxEvent } from "../api/types";
import AttackPanel from "../pages/instructor/AttackPanel";

const fetchApi = vi.hoisted(() => vi.fn());
const runCampaign = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: fetchApi }));
vi.mock("../api/hooks", () => ({
  useRunAttack: () => ({ mutate: vi.fn(), isPending: false }),
  useRunCampaign: () => ({ mutate: runCampaign, isPending: false, error: null, isSuccess: false }),
}));

const timestamp = "2026-11-30T00:00:00Z";
let history: AttackRun[];

beforeEach(() => {
  history = ["run-a", "run-b"].map(id => ({
    id,
    attack_key: "fixture",
    kind: "attack",
    status: "running",
    output: "",
    exit_code: null,
    created_at: timestamp,
    started_at: timestamp,
    finished_at: null,
  }));
  fetchApi.mockReset();
  runCampaign.mockReset();
  fetchApi.mockImplementation(async (path: string) =>
    path.endsWith("/attack-runs") ? history : []);
});

function mount(events: SandboxEvent[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(<AttackPanel sandboxId="lab" events={events} />, {
    wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  });
  return { ...view, client };
}

it("keeps interleaved output in its own run and in chronological order", async () => {
  mount([
    { type: "attack.output", run_id: "run-a", line: "alpha second", ts: timestamp },
    { type: "attack.output", run_id: "run-b", line: "beta only", ts: timestamp },
    { type: "attack.output", run_id: "run-a", line: "alpha first", ts: timestamp },
  ]);
  await screen.findAllByText(/fixture · running/);
  const alpha = screen.getByLabelText("Run run-a");
  const beta = screen.getByLabelText("Run run-b");
  await waitFor(() => expect(alpha.querySelector("pre")?.textContent)
    .toBe("alpha first\nalpha second"));
  expect(within(alpha).queryByText("beta only")).toBeNull();
  expect(within(beta).getByText("beta only")).toBeInTheDocument();
  expect(within(beta).queryByText(/alpha/)).toBeNull();
});

it("shows output received before history loads and replaces it with the saved result", async () => {
  history = [];
  const output: SandboxEvent = {
    type: "attack.output", run_id: "new-run", line: "live fragment", ts: timestamp,
  };
  const page = mount([output]);
  expect(screen.getByText("live fragment")).toBeInTheDocument();
  await waitFor(() => expect(page.client.isFetching()).toBe(0));
  history = [{
    id: "new-run", attack_key: "fixture", kind: "attack", status: "succeeded",
    output: "complete saved output", exit_code: 0,
    created_at: timestamp, started_at: timestamp, finished_at: timestamp,
  }];
  page.rerender(<AttackPanel sandboxId="lab" events={[
    { type: "attack.finished", run_id: "new-run", exit_code: 0, ts: timestamp },
    output,
  ]} />);
  await screen.findByText("complete saved output");
  expect(screen.queryByText("live fragment")).toBeNull();
  expect(screen.getAllByLabelText("Run new-run")).toHaveLength(1);
});

it("uses persisted output for completed runs without repeating their live events", async () => {
  history = [{ ...history[0], status: "failed", exit_code: 1, output: "saved failure" }];
  mount([{ type: "attack.output", run_id: "run-a", line: "saved failure", ts: timestamp }]);
  await screen.findByText(/fixture · failed/);
  expect(screen.getAllByText("saved failure")).toHaveLength(1);
  expect(screen.getByLabelText("Run run-a")).toHaveTextContent("failed");
});

it("starts the campaign for a lab that declares attacks", async () => {
  fetchApi.mockImplementation(async (path: string) => {
    if (path.endsWith("/attack-runs")) return history;
    if (path.endsWith("/attacks")) {
      return [{ key: "recon-nmap", title: "Recon", source_node: "attacker", mitre: "T1046", args: {} }];
    }
    return [];
  });
  mount([]);
  fireEvent.click(await screen.findByRole("button", { name: /run campaign/i }));
  expect(runCampaign).toHaveBeenCalledTimes(1);
});
