import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, formatApiDetail, logout } from "../api/client";
import ApiErrorBox from "../components/ApiErrorBox";
import TablePagination from "../components/TablePagination";
import SandboxesPage from "../pages/instructor/SandboxesPage";
import ScenarioEditorPage from "../pages/instructor/ScenarioEditorPage";
import ScenariosPage from "../pages/instructor/ScenariosPage";
import { useAuth } from "../store/auth";

const mockValidateMutate = vi.fn();
const mockPreviewMutate = vi.fn();
let mockValidateState: {
  data?: { valid: boolean; node_count: number; network_count: number; errors?: string[]; warnings?: string[] };
  variables?: string;
  isPending: boolean;
  error: unknown;
} = { isPending: false, error: null };
let mockPreviewState: {
  data?: { nodes: never[]; edges: never[] };
  variables?: string;
  isPending: boolean;
  error: unknown;
} = { isPending: false, error: null };

const useScenariosMock = vi.fn();
const useSandboxesMock = vi.fn();
const useScenarioMock = vi.fn((): unknown => ({ data: undefined, isPending: false, error: null }));

vi.mock("../api/hooks", () => ({
  qk: { scenarios: ["scenarios"], sandboxes: ["sandboxes"], users: ["users"] },
  useValidateYaml: () => ({ ...mockValidateState, mutate: mockValidateMutate }),
  usePreviewYaml: () => ({ ...mockPreviewState, mutate: mockPreviewMutate }),
  useScenario: () => useScenarioMock(),
  useScenarios: (live?: boolean, offset?: number) => useScenariosMock(live, offset),
  useSandboxes: (filters?: string, offset?: number) => useSandboxesMock(filters, offset),
  useAssignmentStudents: () => ({ data: { items: [], total: 0, limit: 50, offset: 0 }, error: null }),
  useAssignments: () => ({ data: [], error: null, isPending: false }),
  useCreateSandbox: () => ({ mutate: vi.fn(), isPending: false, error: null, data: undefined }),
  useSandboxAction: () => ({ mutate: vi.fn(), isPending: false, tracking: false, error: null }),
  loadScenarioRevision: vi.fn(),
}));

vi.mock("@uiw/react-codemirror", () => {
  const EditorView = { lineWrapping: {} };
  return {
    __esModule: true,
    EditorView,
    default: ({
      value,
      onChange,
    }: {
      value: string;
      onChange?: (val: string) => void;
    }) => (
      <textarea
        aria-label="Scenario YAML"
        value={value}
        onChange={(e) => onChange?.(e.target.value)}
      />
    ),
  };
});

vi.mock("../components/topology/TopologyGraph", () => ({
  default: () => <div data-testid="mock-graph">graph</div>,
}));

describe("ApiErrorBox and formatApiDetail", () => {
  it("formats Pydantic 422 array and string list without raw JSON", () => {
    const pydanticErr = new ApiError(422, [
      { type: "value_error", loc: ["body", "email"], msg: "Invalid email domain" },
      { type: "string_too_short", loc: ["body", "password"], msg: "Must be at least 8 characters" },
    ]);
    expect(pydanticErr.message).toBe(
      "email: Invalid email domain; password: Must be at least 8 characters",
    );

    render(<ApiErrorBox error={pydanticErr} />);
    expect(screen.getByText("email: Invalid email domain")).toBeInTheDocument();
    expect(screen.getByText("password: Must be at least 8 characters")).toBeInTheDocument();
    expect(screen.queryByText(/\{/)).not.toBeInTheDocument();

    expect(formatApiDetail(["Missing lan subnet", "Duplicate node r1"])).toEqual([
      "Missing lan subnet",
      "Duplicate node r1",
    ]);

    const todoErr = new ApiError(501, ["Route missing", "Worker pending"]);
    render(<ApiErrorBox error={todoErr} />);
    expect(screen.getByText(/Not implemented in the backend yet:/)).toBeInTheDocument();
  });
});

describe("ScenarioEditorPage stale result guard", () => {
  it("hides previous validation and preview output when YAML text is edited", () => {
    const initialYaml = `apiVersion: cyberrange.io/v1
kind: Lab
metadata:
  name: my-first-lab
  title: "First lab"
networks:
  - { name: lan1, subnet: 10.0.1.0/24 }
nodes:
  - name: h1
    kind: host
    image: cyberrange/host:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.0.1.10/24 }
  - name: h2
    kind: host
    image: cyberrange/host:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.0.1.20/24 }
`;
    mockValidateState = {
      data: { valid: true, node_count: 2, network_count: 1 },
      variables: initialYaml,
      isPending: false,
      error: null,
    };
    mockPreviewState = {
      data: { nodes: [], edges: [] },
      variables: initialYaml,
      isPending: false,
      error: null,
    };

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/instructor/scenarios/new"]}>
          <Routes>
            <Route path="/instructor/scenarios/new" element={<ScenarioEditorPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(screen.getByText(/Valid — 2 node, 1 network/)).toBeInTheDocument();
    expect(screen.getByTestId("mock-graph")).toBeInTheDocument();

    const editor = screen.getByLabelText("Scenario YAML");
    fireEvent.change(editor, { target: { value: `${initialYaml}\n# edited` } });

    expect(screen.queryByText(/Valid — 2 node/)).not.toBeInTheDocument();
    expect(screen.queryByTestId("mock-graph")).not.toBeInTheDocument();
  });
});

it("protects an open challenge form from either save action and sends a blank topic as a reset", async () => {
  useScenarioMock.mockReturnValue({ data: { etag: '"revision"', scenario: {
    id: "lab-id", slug: "workshop", title: "Workshop", learning_topic: "Custom topic",
    topology_yaml: "metadata: {name: workshop, tags: [routing]}\n",
  } } });
  const fetchMock = vi.fn().mockResolvedValue(Response.json({ id: "lab-id" }));
  vi.stubGlobal("fetch", fetchMock);
  try {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/instructor/scenarios/lab-id"]}>
          <Routes>
            <Route path="/instructor/scenarios/:scenarioId" element={<ScenarioEditorPage />} />
            <Route path="/instructor/scenarios" element={<p>Scenario list</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Add challenge" }));
    fireEvent.change(screen.getByLabelText("Title", { exact: true }), { target: { value: "Draft exercise" } });
    const save = screen.getByRole("button", { name: "Save" });
    const copy = screen.getByRole("button", { name: "Save as new draft" });
    expect(save).toBeDisabled();
    expect(copy).toBeDisabled();
    fireEvent.click(save);
    fireEvent.click(copy);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Title", { exact: true })).toHaveValue("Draft exercise");

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(save).toBeEnabled();
    fireEvent.change(screen.getByLabelText("Learning topic"), { target: { value: "" } });
    fireEvent.click(save);
    expect(await screen.findByText("Scenario list")).toBeVisible();
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject({ learning_topic: "" });
  } finally {
    useScenarioMock.mockReset();
    vi.unstubAllGlobals();
  }
});

describe("TablePagination and staff list pages", () => {
  beforeEach(() => {
    useScenariosMock.mockReset();
    useSandboxesMock.mockReset();
  });

  it("paginates ScenariosPage and disables boundary buttons", () => {
    useScenariosMock.mockImplementation((_live: boolean, offset = 0) => ({
      data: {
        items: [{ id: `s-${offset}`, slug: `slug-${offset}`, title: `Scenario ${offset}`, version: 1, is_published: true }],
        total: 120,
        limit: 50,
        offset,
      },
      isPending: false,
      error: null,
    }));

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ScenariosPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(screen.getByText("1–1 of 120")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(useScenariosMock).toHaveBeenLastCalledWith(false, 50);
  });

  it("resets SandboxesPage pagination offset when filters change", () => {
    useScenariosMock.mockReturnValue({ data: { items: [], total: 0, limit: 50, offset: 0 }, isPending: false, error: null });
    useSandboxesMock.mockImplementation((_filters: string, offset = 0) => ({
      data: {
        items: [{ id: `sb-${offset}0000000`, owner_id: "u1", status: "running", provision_seconds: 1, cleanup_blocked: false }],
        total: 120,
        limit: 50,
        offset,
      },
      isPending: false,
      error: null,
    }));

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <SandboxesPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(useSandboxesMock).toHaveBeenLastCalledWith("", 50);

    fireEvent.click(screen.getByLabelText("Only show sandboxes that need cleanup"));
    expect(useSandboxesMock).toHaveBeenLastCalledWith("cleanup_blocked=true", 0);
  });

  it("renders TablePagination bounds accurately", () => {
    const onChange = vi.fn();
    render(
      <TablePagination
        data={{ total: 60, limit: 50, items: Array.from({ length: 10 }) }}
        offset={50}
        onChange={onChange}
        pending={false}
      />,
    );
    expect(screen.getByText("51–60 of 60")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    expect(onChange).toHaveBeenCalledWith(0);
  });
});

describe("logout keepalive", () => {
  const originalFetch = globalThis.fetch;

  afterEach(() => {
    globalThis.fetch = originalFetch;
    useAuth.getState().clear();
  });

  it("sends POST /auth/logout with keepalive enabled", async () => {
    const fetchSpy = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    globalThis.fetch = fetchSpy as unknown as typeof fetch;
    useAuth.getState().setAccessToken("tok");

    await act(async () => {
      await logout();
    });

    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    const [url, init] = fetchSpy.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/auth/logout");
    expect(init.method).toBe("POST");
    expect(init.keepalive).toBe(true);
    expect(useAuth.getState().accessToken).toBeNull();
  });
});
