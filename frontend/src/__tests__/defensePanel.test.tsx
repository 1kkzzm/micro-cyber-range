import { render, screen } from "@testing-library/react";
import DefensePanel from "../components/DefensePanel";
import type { DefenseRound } from "../api/types";

const { loadDefense } = vi.hoisted(() => ({ loadDefense: vi.fn() }));
vi.mock("../api/hooks", () => ({ useDefenseStatus: loadDefense }));

function renderHistory(history: Partial<DefenseRound>[]) {
  loadDefense.mockReturnValue({
    refetch: vi.fn(),
    data: { enabled: true, rounds: 2, round_seconds: 90, points_sla: 10, points_defense: 10, total_points: 0, history },
  });
  render(<DefensePanel sandboxId="qa" events={[]} />);
}

it("counts ended rounds even when evaluation failed", () => {
  renderHistory([
    { round_no: 1, status: "failed", sla_passed: null, defense_passed: null, points: 0 },
    { round_no: 2, status: "failed", sla_passed: null, defense_passed: null, points: 0 },
  ]);
  expect(screen.getByLabelText("2 of 2 rounds completed")).toHaveTextContent("2/2");
  expect(screen.queryByText("Waiting for the first round…")).not.toBeInTheDocument();
});

it("provides textual check results alongside the result icons", () => {
  renderHistory([{ round_no: 1, status: "finished", sla_passed: true, defense_passed: false, points: 10 }]);
  expect(screen.getByText(": Passed")).toBeInTheDocument();
  expect(screen.getByText(": Failed")).toBeInTheDocument();
});
