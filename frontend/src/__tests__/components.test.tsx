import { render, screen } from "@testing-library/react";
import Leaderboard from "../components/scoreboard/Leaderboard";
import { KIND_STYLE, toElements } from "../components/topology/graphStyle";
import { MOCK_GRAPH } from "../mocks/topology";
import { useAuth } from "../store/auth";

describe("graphStyle.toElements", () => {
  it("map node + edge sang element Cytoscape với màu theo kind", () => {
    const els = toElements(MOCK_GRAPH.nodes, MOCK_GRAPH.edges);
    const r1 = els.find((e) => e.data.id === "r1");
    expect(r1?.group).toBe("nodes");
    expect(r1?.data).toMatchObject({ kind: "router", color: KIND_STYLE.router.color });
    expect(els.filter((e) => e.group === "edges")).toHaveLength(MOCK_GRAPH.edges.length);
  });
});

describe("Leaderboard", () => {
  it("hiển thị thứ hạng", () => {
    render(
      <Leaderboard
        data={{
          scenario_id: null,
          generated_at: new Date().toISOString(),
          entries: [
            { rank: 1, user_id: "u1", username: "sv01", score: 450, solved: 3, last_award_at: null },
            { rank: 2, user_id: "u2", username: "sv02", score: 200, solved: 1, last_award_at: null },
          ],
        }}
      />,
    );
    expect(screen.getByText("sv01")).toBeInTheDocument();
    expect(screen.getByText("450")).toBeInTheDocument();
  });

  it("thông báo khi chưa có điểm", () => {
    render(<Leaderboard data={{ scenario_id: null, generated_at: "", entries: [] }} />);
    expect(screen.getByText(/No scores yet/)).toBeInTheDocument();
  });
});

describe("auth store", () => {
  it("clear xóa token và user", () => {
    useAuth.getState().setAccessToken("a");
    useAuth.getState().clear();
    expect(useAuth.getState().accessToken).toBeNull();
    expect(useAuth.getState().user).toBeNull();
  });

  it("không ghi token vào localStorage", () => {
    useAuth.getState().setAccessToken("bi-mat");
    expect(JSON.stringify({ ...localStorage })).not.toContain("bi-mat");
    useAuth.getState().clear();
  });
});
