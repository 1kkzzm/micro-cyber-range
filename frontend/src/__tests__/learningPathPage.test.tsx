import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import LearningPathPage from "../pages/LearningPathPage";
import { useAuth } from "../store/auth";

vi.mock("../api/hooks", () => ({
  useLearningUpdates: () => {},
  useLearningLabEntry: () => ({
    data: { scenario: { challenges: [{ id: "challenge", description: "Read the note in the workstation.", points: 25 }] } },
  }),
  useLearningPath: () => ({
    data: [{
      title: "General", labs: [{
        id: "scenario", title: "CTF Fundamentals", sandbox_id: null,
        challenges: [{ id: "challenge", key: "hidden", title: "Hidden note", category: "CTF", difficulty: "easy", solved: false, scenario_id: "scenario" }],
      }],
    }],
  }),
}));

function renderPath(role: "student" | "admin") {
  useAuth.getState().setUser({
    id: "account", username: "qa-user", full_name: "QA user", email: "qa@example.com",
    role, is_active: true, created_at: "2026-12-01T00:00:00Z",
  });
  render(<MemoryRouter><LearningPathPage /></MemoryRouter>);
}

afterEach(() => { act(() => useAuth.getState().clear()); });

it("shows the challenge in its category and opens its prompt inline for staff", () => {
  renderPath("admin");
  const topic = screen.getByRole("region", { name: "CTF" });
  fireEvent.click(within(topic).getByRole("button", { name: /Hidden note/ }));
  expect(screen.getByText("Read the note in the workstation.")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /scenario|lab/i })).not.toBeInTheDocument();
  expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
});

it("filters by challenge title and separates reading the challenge from opening the lab", () => {
  renderPath("student");
  expect(screen.queryByRole("link", { name: "Go to lab" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Hidden note/ }));
  expect(screen.getByRole("link", { name: "Go to lab" })).toHaveAttribute("href", "/learning/labs/scenario?challenge=hidden");
  expect(screen.getByRole("progressbar", { name: "CTF progress" })).toBeInTheDocument();
  fireEvent.change(screen.getByRole("searchbox", { name: "Search challenges" }), { target: { value: "absent" } });
  expect(screen.getByText("No matching challenges")).toBeInTheDocument();
});
