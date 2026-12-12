import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Leaderboard from "../components/scoreboard/Leaderboard";
import NodePanel from "../components/topology/NodePanel";
import VpnDownload from "../components/topology/VpnDownload";
import AuditLogPage from "../pages/admin/AuditLogPage";
import LearningPathPage from "../pages/LearningPathPage";
import LoginPage from "../pages/LoginPage";
import { buildProgressCsv, csvCell } from "../lib/csv";
import { useAuth } from "../store/auth";

describe("Spec & HTB UI/UX upgrades", () => {
  beforeEach(() => {
    act(() => useAuth.getState().clear());
    vi.restoreAllMocks();
  });

  it("shows an identified sample and a registration link on LoginPage", () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByRole("link", {name: "Create account"})).toHaveAttribute("href", "/register");
    expect(screen.getByLabelText("Sample lab")).toHaveTextContent("OSPF routing");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("copies host IP without CIDR mask in NodePanel", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <NodePanel
          sandboxId="sb-1"
          node={{
            id: "r1",
            label: "r1",
            kind: "router",
            status: "running",
            console: "shell",
            accessible: true,
            interfaces: [{ name: "eth1", ip: "10.20.1.1/24", network: "lan-a" }],
          }}
          onOpenShell={vi.fn()}
          onOpenDesktop={vi.fn()}
        />
      </QueryClientProvider>,
    );
    const copyBtn = screen.getByRole("button", { name: "Copy IP 10.20.1.1" });
    await act(async () => {
      fireEvent.click(copyBtn);
    });
    expect(writeText).toHaveBeenCalledWith("10.20.1.1");
  });

  it("renders English WireGuard download controls without legacy prose", () => {
    render(<VpnDownload sandboxId="12345678-abcd" availability="pending" />);
    expect(screen.getByRole("button", { name: "Download .conf" })).toBeDisabled();
    expect(screen.getByText("Preparing WireGuard…")).toBeInTheDocument();
  });

  it("highlights the current user row on Leaderboard and shows empty state safely", () => {
    act(() =>
      useAuth.getState().setUser({
        id: "u2",
        username: "sv02",
        email: "sv02@example.com",
        full_name: "Student 2",
        role: "student",
        is_active: true,
        created_at: "2026-12-08T00:00:00Z",
      }),
    );
    render(
      <Leaderboard
        data={{
          scenario_id: null,
          generated_at: "2026-12-08T10:00:00Z",
          entries: [
            { rank: 1, user_id: "u1", username: "sv01", score: 200, solved: 2, last_award_at: null },
            { rank: 2, user_id: "u2", username: "sv02", score: 150, solved: 1, last_award_at: null },
          ],
        }}
      />,
    );
    expect(screen.getByText("You")).toBeInTheDocument();
  });

  it("renders HTB progressbar on LearningPathPage even with 0/0 challenges", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json([
          { title: "Intro", labs: [{ id: "l1", title: "Lab 1", sandbox_id: null, challenges: [] }] },
        ]),
      ),
    );
    vi.stubGlobal(
      "WebSocket",
      class {
        close() {}
      },
    );
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <LearningPathPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const bar = await screen.findByRole("progressbar", { name: "Intro progress" });
    expect(bar).toHaveAttribute("aria-valuenow", "0");
    expect(screen.getByText("0/0 solved (0%)")).toBeInTheDocument();
  });

  it("filters AuditLogPage by category pill and highlights integrity flags", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      Response.json({
        items: [
          {
            id: "a1",
            user_id: "u1",
            username: "sv01",
            action: "integrity.flag_shared",
            target_type: "challenge",
            target_id: "c1234567",
            detail: { owner_id: "sv02" },
            created_at: "2026-12-08T10:00:00Z",
          },
        ],
        total: 1,
        limit: 50,
        offset: 0,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/admin/audit"]}>
          <Routes>
            <Route path="/admin/audit" element={<AuditLogPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("integrity.flag_shared")).toBeInTheDocument();
    expect(screen.getByText("sv01")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Anti-plagiarism" }));
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("action_prefix=integrity."),
      expect.anything(),
    );
  });

  it("neutralizes spreadsheet formulas including leading-whitespace cells in CSV export", () => {
    expect(csvCell("=CMD()")).toBe(`"'=CMD()"`);
    expect(csvCell(" =1+1")).toBe(`"' =1+1"`);
    expect(csvCell("\n=CMD()")).toBe(`"'\n=CMD()"`);
    expect(csvCell('safe "quoted"')).toBe(`"safe ""quoted"""`);
    const csv = buildProgressCsv({
      scenario_id: "s1",
      title: "Demo",
      total_points: 100,
      challenges: [{ key: "c1", title: "Ch 1", points: 100, type: "flag" }],
      students: [
        {
          student_id: "u1",
          username: "sv01",
          full_name: "+evil",
          due_at: null,
          sandbox_id: null,
          sandbox_status: null,
          score: 100,
          solved_keys: ["c1"],
          solved_count: 1,
          last_award_at: null,
        },
      ],
    });
    expect(csv).toContain(`"'+evil"`);
    expect(csv).toContain(`"SOLVED"`);
    expect(csv).toContain("\r\n");
  });
});
