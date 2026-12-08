import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import DashboardPage from "../pages/DashboardPage";
import LabsPage from "../pages/LabsPage";
import { useAuth } from "../store/auth";

const { loadScenarios } = vi.hoisted(() => ({ loadScenarios: vi.fn() }));
vi.mock("../api/hooks", () => ({
  qk: { sandboxes: ["sandboxes"] },
  useAssignments: () => ({ data: [] }),
  useCreateSandbox: () => ({}),
  useLearningPath: () => ({ data: [] }),
  useLearningProgress: () => ({}),
  useLearningUpdates: () => {},
  useSandboxAction: () => ({}),
  useSandboxes: () => ({ data: { items: [] } }),
  useScenarios: (...args: unknown[]) => loadScenarios(...args),
  useScoreboard: () => ({}),
}));
vi.mock("../lib/ws", () => ({ useSandboxEvents: () => {} }));

function renderWorkspace(role: "student" | "admin", Page = LabsPage) {
  useAuth.getState().setUser({
    id: "qa-user", username: "learner", full_name: "QA user", email: "learner@example.com",
    role, is_active: true, created_at: "2026-12-01T00:00:00Z",
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><Page /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  loadScenarios.mockReset();
  loadScenarios.mockImplementation((_live, _offset, category) => ({
    data: {
      items: [
        ...(category === "ctf" ? [] : [{
          id: "defense", title: "SOC Incident Triage", difficulty: "medium", lab_category: "defense",
        }]),
        ...(category === "defense" ? [] : [{
          id: "ctf", title: "CTF Fundamentals", difficulty: "easy", lab_category: "ctf",
        }]),
      ],
      total: category ? 1 : 2, limit: 50,
    },
  }));
});

afterEach(() => { act(() => useAuth.getState().clear()); });

it("filters a student's assigned labs when selecting a category", () => {
  renderWorkspace("student");
  const categories = within(screen.getByRole("navigation", { name: "Lab categories" }));
  expect(screen.getByRole("heading", { name: "CTF Fundamentals" })).toBeInTheDocument();
  fireEvent.click(categories.getByRole("link", { name: /Defense Exercises/ }));
  expect(loadScenarios).toHaveBeenLastCalledWith(true, 0, "defense");
  expect(screen.getByRole("heading", { name: "SOC Incident Triage" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "CTF Fundamentals" })).not.toBeInTheDocument();
});

it("keeps category navigation on the Labs page for an administrator", () => {
  renderWorkspace("admin");
  const categories = within(screen.getByRole("navigation", { name: "Lab categories" }));
  expect(categories.getByRole("link", { name: /Network Labs/ }))
    .toHaveAttribute("href", "/labs?category=network");
});

it("shows progress and leaves lab management to the Labs page", () => {
  renderWorkspace("student", DashboardPage);
  expect(screen.getByText("Challenges solved")).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "My sandboxes" })).not.toBeInTheDocument();
  expect(loadScenarios).not.toHaveBeenCalled();
});
