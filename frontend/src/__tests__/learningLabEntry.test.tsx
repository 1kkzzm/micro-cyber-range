import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { learningLabLink } from "../lib/learningLinks";
import LearningLabPage from "../pages/LearningLabPage";
import { useAuth } from "../store/auth";

afterEach(() => {
  onlineManager.setOnline(true);
  vi.unstubAllGlobals();
  act(() => useAuth.getState().clear());
});

const scenario = { id: "workshop", title: "Workshop", challenges: [{ key: "worksheet", title: "Worksheet" }] };

function LabTarget() {
  const location = useLocation();
  return <p>{location.pathname}{location.hash}</p>;
}

function renderCachedEntry(role: "student" | "admin" = "student") {
  useAuth.getState().setUser({
    id: "learner", username: "learner", full_name: "Learner", email: "learner@example.com",
    role, is_active: true, created_at: "2026-12-01T00:00:00Z",
  });
  const query = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 5000 } } });
  query.setQueryData(["learning", "entry", scenario.id], { scenario, action: "resume", sandbox_id: "closed-id" });
  render(
    <QueryClientProvider client={query}>
      <MemoryRouter initialEntries={[learningLabLink(scenario.id, "worksheet")]}>
        <Routes>
          <Route path="/learning/labs/:scenarioId" element={<LearningLabPage />} />
          <Route path="/labs/:sandboxId" element={<LabTarget />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it.each([
  { action: "start", sandbox_id: null, button: "Start lab" },
  { action: "cleanup", sandbox_id: "expired-id", button: "Close previous lab" },
])("waits for a fresh entry before displaying $button", async ({ action, sandbox_id, button }) => {
  let reply!: (response: Response) => void;
  const fetch = vi.fn(() => new Promise<Response>((resolve) => { reply = resolve; }));
  vi.stubGlobal("fetch", fetch);
  renderCachedEntry();

  await waitFor(() => expect(fetch).toHaveBeenCalledWith("/api/v1/learning/labs/workshop", expect.anything()));
  expect(screen.queryByText("/labs/closed-id#challenge-worksheet")).not.toBeInTheDocument();
  await act(async () => reply(Response.json({ scenario, action, sandbox_id })));
  expect(await screen.findByRole("button", { name: button })).toBeEnabled();
  expect(screen.getByText("Worksheet")).toBeVisible();
});

it("creates an admin-owned practice workspace for an eligible scenario", async () => {
  const fetch = vi.fn(async (_url: string, options?: RequestInit) => {
    if (options?.method === "POST") return Response.json({ id: "admin-practice" });
    return Response.json({ scenario, action: "start", mode: "network", can_practice: true });
  });
  vi.stubGlobal("fetch", fetch);
  renderCachedEntry("admin");

  const start = await screen.findByRole("button", { name: "Start practice" });
  act(() => start.click());
  expect(await screen.findByText("/labs/admin-practice#challenge-worksheet")).toBeVisible();
  expect(fetch).toHaveBeenCalledWith("/api/v1/sandboxes", expect.objectContaining({
    method: "POST", body: JSON.stringify({ scenario_id: scenario.id, practice: true }),
  }));
});

it("opens the current sandbox and keeps the targeted challenge when the old ID changed", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({
    scenario, action: "resume", sandbox_id: "current-id",
  })));
  renderCachedEntry();

  expect(await screen.findByText("/labs/current-id#challenge-worksheet")).toBeVisible();
  expect(screen.queryByText("/labs/closed-id#challenge-worksheet")).not.toBeInTheDocument();
});

it("shows cleanup after polling until the expired lab's node operation finishes", async () => {
  let action = "waiting";
  const fetch = vi.fn(async () => Response.json({ scenario, action, sandbox_id: "expired-id" }));
  vi.stubGlobal("fetch", fetch);
  renderCachedEntry();

  const waiting = await screen.findByText(/^Waiting for the previous lab/);
  expect(waiting).toHaveAttribute("role", "status");
  expect(screen.queryByRole("button", { name: "Close previous lab" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Start lab" })).not.toBeInTheDocument();

  action = "cleanup";
  expect(await screen.findByRole("button", { name: "Close previous lab" }, { timeout: 4500 })).toBeEnabled();
  expect(waiting).not.toBeInTheDocument();
  expect(screen.getByText("Worksheet")).toBeVisible();
});

it("does not open a cached sandbox when the fresh request is paused offline", async () => {
  onlineManager.setOnline(false);
  const fetch = vi.fn().mockResolvedValue(Response.json({ scenario, action: "start", sandbox_id: null }));
  vi.stubGlobal("fetch", fetch);
  renderCachedEntry();

  expect(screen.getByText("Waiting for a connection…")).toBeVisible();
  expect(screen.queryByText("/labs/closed-id#challenge-worksheet")).not.toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();
  act(() => onlineManager.setOnline(true));
  expect(await screen.findByRole("button", { name: "Start lab" })).toBeEnabled();
});
