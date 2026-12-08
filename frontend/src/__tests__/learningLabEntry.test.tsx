import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { learningLabLink } from "../lib/learningLinks";
import LearningLabPage from "../pages/LearningLabPage";

afterEach(() => {
  onlineManager.setOnline(true);
  vi.unstubAllGlobals();
});

const scenario = { id: "workshop", title: "Workshop", challenges: [{ key: "worksheet", title: "Worksheet" }] };

function LabTarget() {
  const location = useLocation();
  return <p>{location.pathname}{location.hash}</p>;
}

function renderCachedEntry() {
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

it("opens the current sandbox and keeps the targeted challenge when the old ID changed", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({
    scenario, action: "resume", sandbox_id: "current-id",
  })));
  renderCachedEntry();

  expect(await screen.findByText("/labs/current-id#challenge-worksheet")).toBeVisible();
  expect(screen.queryByText("/labs/closed-id#challenge-worksheet")).not.toBeInTheDocument();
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
