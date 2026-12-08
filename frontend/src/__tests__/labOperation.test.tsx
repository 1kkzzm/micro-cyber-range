import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { loadScenarioRevision, qk, useNodeAction } from "../api/hooks";
import { api } from "../api/client";
import TrafficPanel from "../pages/instructor/TrafficPanel";

afterEach(() => vi.unstubAllGlobals());

it("uses the operation monitor for a node result without a WebSocket event", async () => {
  const fetched = vi.fn((url: string) => {
    if (url.endsWith("/nodes/router/actions/restart")) {
      return Promise.resolve(Response.json({ job_id: "job-1", status: "queued" }, { status: 202 }));
    }
    if (url.endsWith("/sandboxes/sb-1/operations/job-1")) {
      return Promise.resolve(Response.json({ status: "failed", error_message: "Could not restart" }));
    }
    throw new Error("Unexpected path: " + url);
  });
  vi.stubGlobal("fetch", fetched);
  const query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(query, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => (
    <QueryClientProvider client={query}>{children}</QueryClientProvider>
  );
  const { result } = renderHook(() => useNodeAction("sb-1"), { wrapper });
  act(() => result.current.mutate({ node: "router", action: "restart" }));
  await waitFor(() => expect(result.current.operation?.status).toBe("failed"));
  expect(result.current.tracking).toBe(false);
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: qk.topology("sb-1") }));
});

it("refreshes a pending node result when the sandbox revision advances", async () => {
  let status = "running";
  const fetched = vi.fn((url: string) => Promise.resolve(
    url.endsWith("/actions/restart")
      ? Response.json({ job_id: "job-1", status: "queued" }, { status: 202 })
      : Response.json({ status }),
  ));
  vi.stubGlobal("fetch", fetched);
  const query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: PropsWithChildren) => (
    <QueryClientProvider client={query}>{children}</QueryClientProvider>
  );
  const { result, rerender } = renderHook(({ revision }) => useNodeAction("sb-1", revision), {
    initialProps: { revision: 1 }, wrapper,
  });
  act(() => result.current.mutate({ node: "router", action: "restart" }));
  await waitFor(() => expect(result.current.operation?.status).toBe("running"));
  status = "succeeded";
  rerender({ revision: 2 });
  await waitFor(() => expect(result.current.operation?.status).toBe("succeeded"));
  expect(result.current.tracking).toBe(false);
});

it("passes the original scenario revision validator on a write", async () => {
  const fetched = vi.fn((_url: string, options: RequestInit) =>
    Promise.resolve(Response.json({ id: "test", version: 1 }, {
      headers: options.method === "GET" ? { ETag: '"original-tag"' } : {},
    })),
  );
  vi.stubGlobal("fetch", fetched);
  const { etag } = await loadScenarioRevision("test");
  await api("/scenarios/test", { method: "PATCH", ifMatch: etag, body: { is_published: true } });
  expect(fetched.mock.calls[1][1].headers).toMatchObject({ "If-Match": '"original-tag"' });
});

it("shows the result of a declared background traffic action", async () => {
  let status = "idle";
  const run = { id: "job-1", attack_key: "normal-icmp", kind: "traffic", output: "" };
  const fetch = vi.fn((url: string, options: RequestInit) => {
    if (url.endsWith("/traffic")) return Response.json([
      { name: "normal-icmp", from: "generator", profile: "icmp", target: "web", rate: "1/s", autostart: false },
    ]);
    if (url.endsWith("/normal-icmp/start") && options.method === "POST") {
      status = "queued";
      return Response.json({ ...run, status }, { status: 202 });
    }
    if (url.endsWith("/attack-runs")) return Response.json(status === "idle" ? [] : [
      { ...run, status, output: status === "succeeded" ? "start normal-icmp" : "" },
    ]);
    throw new Error("Unexpected path: " + url);
  });
  vi.stubGlobal("fetch", fetch);
  const query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={query}><TrafficPanel sandboxId="sb-1" available /></QueryClientProvider>);
  const start = await screen.findByRole("button", { name: "Start normal-icmp" });
  fireEvent.click(start);
  await screen.findByText("queued");
  expect(start).toBeDisabled();
  status = "succeeded";
  await screen.findByText("start normal-icmp", {}, { timeout: 3000 });
  expect(start).toBeEnabled();
});
