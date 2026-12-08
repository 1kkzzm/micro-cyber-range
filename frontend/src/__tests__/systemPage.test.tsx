import { render, screen } from "@testing-library/react";
import { Sparkline, StatsView } from "../pages/admin/SystemPage";
import { appendPoint } from "../pages/admin/systemStats";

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
  app_mem_platform_mb: 600,
  app_mem_sandboxes_mb: 200,
  snapshot_age_s: 3,
};

describe("SystemPage / StatsView", () => {
  it("hiển thị CPU, RAM của Cyber Range và số tài nguyên sandbox", () => {
    render(<StatsView data={base} history={[]} />);
    expect(screen.getByText("12.5%")).toBeInTheDocument();
    // RAM chỉ gồm container của Cyber Range, không phải số "used" của cả host (697 MB)
    expect(screen.getByText("800 MB")).toBeInTheDocument();
    expect(screen.getByText(/platform 600 MB · sandboxes 200 MB · 31% of the 2.5 GB budget/)).toBeInTheDocument();
    expect(screen.queryByText(/697/)).not.toBeInTheDocument();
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
          app_mem_platform_mb: null,
          app_mem_sandboxes_mb: null,
          snapshot_age_s: null,
        }}
        history={[]}
      />,
    );
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(4);
    expect(screen.getByText("no data from the worker yet")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("No fresh data from the worker");
  });
});

describe("appendPoint", () => {
  it("tính RAM theo % ngân sách 2.5 GB", () => {
    expect(appendPoint([], base)).toEqual([{ cpu: 12.5, mem: 31.25 }]);
  });

  it("chưa có snapshot RAM thì giữ giá trị trước, không vẽ 0% giả", () => {
    const stale = { ...base, app_mem_platform_mb: null, app_mem_sandboxes_mb: null };
    expect(appendPoint([{ cpu: 1, mem: 40 }], stale).at(-1)).toEqual({ cpu: 12.5, mem: 40 });
    expect(appendPoint([], stale)).toEqual([{ cpu: 12.5, mem: 0 }]);
  });

  it("giữ tối đa 60 điểm", () => {
    const full = Array.from({ length: 60 }, (_, i) => ({ cpu: i, mem: i }));
    const next = appendPoint(full, base);
    expect(next).toHaveLength(60);
    expect(next[0]).toEqual({ cpu: 1, mem: 1 });
  });
});

describe("Sparkline", () => {
  it("vẽ polyline khi có >= 2 điểm", () => {
    render(<Sparkline values={[10, 50, 90]} color="#fff" label="CPU, last 5 min" />);
    const svg = screen.getByRole("img", { name: "CPU, last 5 min" });
    expect(svg.querySelector("polyline")?.getAttribute("points")?.split(" ")).toHaveLength(3);
  });
});
