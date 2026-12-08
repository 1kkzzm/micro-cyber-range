import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { loadScenarioRevision, qk, useNodeAction } from "../api/hooks";
import { api } from "../api/client";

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
