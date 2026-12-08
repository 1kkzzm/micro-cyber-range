import { act, fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router";
import { useSandboxEvents } from "../lib/ws";
import LabPage from "../pages/LabPage";
import { useAuth } from "../store/auth";

const mutate = vi.hoisted(() => vi.fn());
const refreshAlerts = vi.hoisted(() => vi.fn());
const refreshChallenges = vi.hoisted(() => vi.fn());
vi.mock("../lib/ws", () => ({ useSandboxEvents: vi.fn() }));
vi.mock("../components/terminal/WebTerminal", () => ({ default: () => null }));
vi.mock("../api/hooks", () => ({
  useAlerts: () => ({ refetch: refreshAlerts }),
  useTopology: () => ({ refetchSnapshot: vi.fn() }),
  useChallenges: () => ({ refetch: refreshChallenges, data: [{ key: "shared", title: "Lab flag", type: "flag", points: 50, solved: false, hints: ["Đọc hướng dẫn của lab"] }] }),
  useSubmitChallenge: () => ({ mutate }),
  useSandboxAction: () => ({ mutate: vi.fn(), isPending: false, tracking: false, error: null }),
  useRunChecks: () => ({ mutate: vi.fn(), isPending: false, error: null, reset: vi.fn() }),
}));

it("only offers staff manual grading and submits the challenge after confirmation", () => {
  const user = {
    id: "account", username: "grader", email: "grader@example.test",
    full_name: "Grader", is_active: true, created_at: "2026-01-01T00:00:00Z",
  };
  useAuth.getState().setUser({ ...user, role: "student" });
  try {
    render(
      <MemoryRouter initialEntries={["/labs/a"]}>
        <Routes><Route path="/labs/:sandboxId" element={<LabPage />} /></Routes>
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: "Award points for Lab flag" })).not.toBeInTheDocument();
    act(() => useAuth.getState().setUser({ ...user, role: "instructor" }));
    const award = screen.getByRole("button", { name: "Award points for Lab flag" });
    fireEvent.click(award);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.click(award);
    fireEvent.click(screen.getByRole("dialog").querySelector("button.btn-primary")!);
    expect(mutate).toHaveBeenCalledExactlyOnceWith({ challenge_key: "shared" });
  } finally {
    act(() => useAuth.getState().clear());
  }
});

it("clears the previous sandbox's flag draft when navigating between labs", () => {
  render(
    <MemoryRouter initialEntries={["/labs/a"]}>
      <Link to="/labs/b">Lab B</Link>
      <Routes><Route path="/labs/:sandboxId" element={<LabPage />} /></Routes>
    </MemoryRouter>,
  );
  fireEvent.change(screen.getByPlaceholderText("CR{...}"), { target: { value: "draft-from-a" } });
  fireEvent.click(screen.getByText("Lab B"));
  expect(screen.getByPlaceholderText("CR{...}")).toHaveValue("");
});

it("refreshes alerts when the active sandbox receives an IDS event", () => {
  render(
    <MemoryRouter initialEntries={["/labs/active"]}>
      <Routes><Route path="/labs/:sandboxId" element={<LabPage />} /></Routes>
    </MemoryRouter>,
  );
  const [id, receive] = vi.mocked(useSandboxEvents).mock.lastCall!;
  expect(id).toBe("active");
  act(() => receive({ type: "ids.alert", signature: "fixture", src_ip: "192.0.2.1",
    dest_ip: "192.0.2.2", ts: "2026-11-29T00:00:00Z" }));
  expect(refreshAlerts).toHaveBeenCalledOnce();
});

it("only submits a nonempty flag for the selected challenge", () => {
  render(
    <MemoryRouter initialEntries={["/labs/a"]}>
      <Routes><Route path="/labs/:sandboxId" element={<LabPage />} /></Routes>
    </MemoryRouter>,
  );
  const input = screen.getByRole("textbox", { name: "Flag for Lab flag" });
  const submit = screen.getByRole("button", { name: "Submit" });
  fireEvent.change(input, { target: { value: "   " } });
  expect(submit).toBeDisabled();
  fireEvent.change(input, { target: { value: " fixture " } });
  fireEvent.click(submit);
  expect(mutate).toHaveBeenCalledWith({ challenge_key: "shared", flag: "fixture" });
  fireEvent.click(screen.getByText("Hint"));
  expect(screen.getByText("Đọc hướng dẫn của lab")).toBeVisible();
});

it("refreshes the challenge snapshot after subscription and when grading finishes", () => {
  render(
    <MemoryRouter initialEntries={["/labs/active"]}>
      <Routes><Route path="/labs/:sandboxId" element={<LabPage />} /></Routes>
    </MemoryRouter>,
  );
  const [id, receive, options] = vi.mocked(useSandboxEvents).mock.lastCall!;
  expect(id).toBe("active");
  act(() => options?.onReady?.());
  expect(refreshChallenges).toHaveBeenCalledTimes(1);
  expect(refreshAlerts).toHaveBeenCalledOnce();
  act(() => receive({ type: "check.result", challenge: "routing", passed: true,
    ts: "2026-11-29T00:00:00Z" }));
  expect(refreshChallenges).toHaveBeenCalledTimes(2);
  act(() => receive({ type: "challenge.solved", challenge: "shared", ts: "2026-11-29T00:00:00Z" }));
  expect(refreshChallenges).toHaveBeenCalledTimes(3);
});
