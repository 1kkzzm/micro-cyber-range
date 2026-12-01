import { act, fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router";
import { useSandboxEvents } from "../lib/ws";
import LabPage from "../pages/LabPage";

const mutate = vi.hoisted(() => vi.fn());
const refreshAlerts = vi.hoisted(() => vi.fn());
const refreshChallenges = vi.hoisted(() => vi.fn());
vi.mock("../lib/ws", () => ({ useSandboxEvents: vi.fn() }));
vi.mock("../components/terminal/WebTerminal", () => ({ default: () => null }));
vi.mock("../api/hooks", () => ({
  useAlerts: () => ({ refetch: refreshAlerts }),
  useTopology: () => ({ refetchSnapshot: vi.fn() }),
  useChallenges: () => ({ refetch: refreshChallenges, data: [{ key: "shared", title: "Lab flag", type: "flag", points: 50, solved: false, hints: ["Đọc hướng dẫn của lab"] }] }),
  useSubmitFlag: () => ({ mutate }),
}));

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
});
