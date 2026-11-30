import { render, screen } from "@testing-library/react";
import { Sparkline, StatsView } from "../pages/admin/SystemPage";

const base = {
  cpu_percent: 12.5,
  mem_total_mb: 5925,
  mem_used_mb: 697,
  mem_available_mb: 5228,
  load_avg: [0.1, 0.2, 0.3],
  active_sandboxes: 1,
  reserved_sandboxes: 1,
  blocked_sandbox_cleanups: 0,
  containers: 5,
  containers_running: 4,
  bridges: 2,
  veths: 6,
  snapshot_age_s: 3,
};

describe("SystemPage / StatsView", () => {
  it("hiển thị CPU, RAM và số tài nguyên sandbox", () => {
    render(<StatsView data={base} history={[]} />);
    expect(screen.getByText("12.5%")).toBeInTheDocument();
    expect(screen.getByText("697 / 5925 MB")).toBeInTheDocument();
    expect(screen.getByText("4 / 5")).toBeInTheDocument();
    expect(screen.getByText("6")).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("báo khi chưa có snapshot từ worker", () => {
    render(
      <StatsView
        data={{
          ...base,
          containers: null,
          containers_running: null,
          bridges: null,
          veths: null,
          snapshot_age_s: null,
        }}
        history={[]}
      />,
    );
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByRole("status")).toHaveTextContent("No fresh data from the worker");
  });
});

describe("Sparkline", () => {
  it("vẽ polyline khi có >= 2 điểm", () => {
    render(<Sparkline values={[10, 50, 90]} color="#fff" label="CPU, last 5 min" />);
    const svg = screen.getByRole("img", { name: "CPU, last 5 min" });
    expect(svg.querySelector("polyline")?.getAttribute("points")?.split(" ")).toHaveLength(3);
  });
});
