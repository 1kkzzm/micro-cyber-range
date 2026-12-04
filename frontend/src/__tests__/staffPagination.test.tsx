import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import UsersPage from "../pages/admin/UsersPage";
import SandboxesPage from "../pages/instructor/SandboxesPage";
import ScenariosPage from "../pages/instructor/ScenariosPage";

afterEach(() => vi.unstubAllGlobals());

function renderPage(page: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>{page}</MemoryRouter></QueryClientProvider>);
}

it.each([
  { page: <ScenariosPage />, path: "/scenarios", limit: 50, label: "Kịch bản" },
  { page: <UsersPage />, path: "/users", limit: 200, label: "Tài khoản" },
])("loads the next and previous pages for $path", async ({ page, path, limit, label }) => {
  const fetch = vi.fn(async (input: string) => {
    const url = new URL(input, "http://localhost");
    const offset = Number(url.searchParams.get("offset") ?? 0);
    const name = `${label} ${offset ? "cuối" : "đầu"}`;
    const items = Array.from({ length: offset ? 1 : limit }, (_, index) => ({
      id: `${offset + index}`, title: `${name} ${index + 1}`, username: `${name} ${index + 1}`,
    }));
    return Response.json({ items, total: limit + 1, limit, offset });
  });
  vi.stubGlobal("fetch", fetch);
  renderPage(page);

  expect(await screen.findByText(`${label} đầu 1`)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Trang sau" }));
  expect(await screen.findByText(`${label} cuối 1`)).toBeVisible();
  expect(screen.getByRole("button", { name: "Trang sau" })).toHaveAttribute("aria-disabled", "true");
  expect(fetch.mock.calls[1][0]).toMatch(new RegExp(`${path}\\?.*offset=${limit}$`));
  fireEvent.click(screen.getByRole("button", { name: "Trang trước" }));
  expect(await screen.findByText(`${label} đầu 1`)).toBeVisible();
});

it("resets the sandbox page when the cleanup filter changes", async () => {
  const fetch = vi.fn(async (input: string) => {
    const url = new URL(input, "http://localhost");
    const offset = Number(url.searchParams.get("offset") ?? 0);
    if (!url.pathname.endsWith("/sandboxes")) {
      return Response.json({ items: [], total: 0, limit: 50, offset });
    }
    const blocked = url.searchParams.get("cleanup_blocked") === "true";
    const id = blocked ? "blocked1" : offset ? "second01" : "first001";
    return Response.json({
      items: [{ id, owner_id: "student1", status: "stopped", cleanup_blocked: blocked }],
      total: blocked ? 1 : 51, limit: 50, offset,
    });
  });
  vi.stubGlobal("fetch", fetch);
  renderPage(<SandboxesPage />);

  expect(await screen.findByRole("link", { name: "first001" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Trang sau" }));
  expect(await screen.findByRole("link", { name: "second01" })).toBeVisible();
  fireEvent.click(screen.getByRole("checkbox", { name: "Chỉ hiện sandbox cần dọn lại" }));
  expect(await screen.findByRole("link", { name: "blocked1" })).toBeVisible();
  expect(fetch.mock.calls.map(([url]) => url)).toContain("/api/v1/sandboxes?cleanup_blocked=true");
});
