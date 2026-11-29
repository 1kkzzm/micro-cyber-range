import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, logout, refreshSession } from "../api/client";
import type { User } from "../api/types";
import AppLayout from "../components/layout/AppLayout";
import RequireRole from "../components/layout/RequireRole";
import { useAuth } from "../store/auth";

/** Server giả: route theo path; ghi lại mọi lời gọi để đếm. */
type Handler = (init: RequestInit) => Response | Promise<Response>;
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

let routes: Record<string, Handler>;
let calls: string[];

beforeEach(() => {
  calls = [];
  routes = {};
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const path = url.replace("/api/v1", "");
      calls.push(path);
      const h = routes[path];
      if (!h) throw new Error(`route giả chưa khai báo: ${path}`);
      return h(init);
    }),
  );
  useAuth.getState().clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const bearer = (init: RequestInit) => (init.headers as Record<string, string>)?.Authorization;
const student: User = {
  id: "u1",
  username: "sv01",
  email: "sv01@test.local",
  full_name: "",
  role: "student",
  is_active: true,
  created_at: "2026-11-22T00:00:00Z",
} as User;

describe("api() làm mới phiên", () => {
  it("3 request cùng gặp 401 chỉ gọi refresh 1 lần rồi gọi lại với token mới", async () => {
    useAuth.getState().setAccessToken("cu");
    routes["/scenarios"] = (init) =>
      bearer(init) === "Bearer moi" ? json(200, []) : json(401, {});
    routes["/auth/refresh"] = async () => {
      await new Promise((r) => setTimeout(r, 20)); // refresh chậm: 3 request đều phải chờ chung
      return json(200, { access_token: "moi", token_type: "bearer", expires_in: 1800 });
    };
    const results = await Promise.all([api("/scenarios"), api("/scenarios"), api("/scenarios")]);
    expect(results).toEqual([[], [], []]);
    expect(calls.filter((c) => c === "/auth/refresh")).toHaveLength(1);
    expect(useAuth.getState().accessToken).toBe("moi");
  });

  it("refresh 401 thì xóa phiên và ném 401", async () => {
    useAuth.getState().setAccessToken("cu");
    useAuth.getState().setUser(student);
    routes["/scenarios"] = () => json(401, { detail: "hết hạn" });
    routes["/auth/refresh"] = () => json(401, { detail: "Refresh token đã được dùng" });
    await expect(api("/scenarios")).rejects.toMatchObject({ status: 401 });
    expect(useAuth.getState().accessToken).toBeNull();
    expect(useAuth.getState().user).toBeNull();
  });

  it("refresh 503 thì giữ phiên và ném 503 để người dùng thử lại", async () => {
    useAuth.getState().setAccessToken("cu");
    useAuth.getState().setUser(student);
    routes["/scenarios"] = () => json(401, {});
    routes["/auth/refresh"] = () => json(503, { detail: "Redis down" });
    const err = (await api("/scenarios").catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(503);
    expect(useAuth.getState().accessToken).toBe("cu");
    expect(useAuth.getState().user).toEqual(student);
  });

  it("lỗi mạng khi refresh cũng giữ phiên", async () => {
    useAuth.getState().setAccessToken("cu");
    routes["/scenarios"] = () => json(401, {});
    routes["/auth/refresh"] = () => {
      throw new TypeError("Failed to fetch");
    };
    await expect(api("/scenarios")).rejects.toMatchObject({ status: 503 });
    expect(useAuth.getState().accessToken).toBe("cu");
  });

  it("retry: false (đăng nhập sai) không kích hoạt refresh", async () => {
    routes["/auth/login"] = () => json(401, { detail: "Sai tên đăng nhập hoặc mật khẩu" });
    await expect(
      api("/auth/login", { method: "POST", body: {}, retry: false }),
    ).rejects.toMatchObject({ status: 401 });
    expect(calls).toEqual(["/auth/login"]);
  });
});

function renderGuard(roles?: ("student" | "instructor" | "admin")[]) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/khu-vuc"]}>
        <Routes>
          <Route path="/login" element={<div>TRANG LOGIN</div>} />
          <Route path="/" element={<div>DASHBOARD</div>} />
          <Route element={<RequireRole roles={roles} />}>
            <Route path="/khu-vuc" element={<div>NỘI DUNG BẢO VỆ</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("RequireRole", () => {
  it("chưa đăng nhập (refresh cookie không hợp lệ) thì về /login", async () => {
    routes["/auth/refresh"] = () => json(401, {});
    renderGuard();
    expect(await screen.findByText("TRANG LOGIN")).toBeInTheDocument();
  });

  it("tải lại trang: refresh bằng cookie thành công thì vào được trang", async () => {
    routes["/auth/refresh"] = () =>
      json(200, { access_token: "moi", token_type: "bearer", expires_in: 1800 });
    routes["/auth/me"] = (init) =>
      bearer(init) === "Bearer moi" ? json(200, student) : json(401, {});
    renderGuard();
    expect(await screen.findByText("NỘI DUNG BẢO VỆ")).toBeInTheDocument();
  });

  it("máy chủ không trả lời khi khôi phục phiên thì hiện nút thử lại, không đá ra login", async () => {
    routes["/auth/refresh"] = () => json(503, {});
    renderGuard();
    expect(await screen.findByText("Thử lại")).toBeInTheDocument();
    expect(screen.queryByText("TRANG LOGIN")).not.toBeInTheDocument();
  });

  it("sai role thì về dashboard", async () => {
    useAuth.getState().setAccessToken("t");
    useAuth.getState().setUser(student);
    renderGuard(["admin"]);
    expect(await screen.findByText("DASHBOARD")).toBeInTheDocument();
  });

  it("lỗi /auth/me thì hiện lỗi và nút thử lại thay vì kẹt ở 'Đang tải…'", async () => {
    useAuth.getState().setAccessToken("t");
    routes["/auth/me"] = () => json(500, { detail: "DB lỗi" });
    renderGuard();
    expect(await screen.findByText("Thử lại")).toBeInTheDocument();
    expect(screen.queryByText("Đang tải…")).not.toBeInTheDocument();
  });

  it("refresh trả 200 nhưng body không phải JSON thì hiện 'Thử lại', không kẹt 'Đang tải…'", async () => {
    routes["/auth/refresh"] = () => new Response("<html>bad</html>", { status: 200 });
    renderGuard();
    expect(await screen.findByText("Thử lại")).toBeInTheDocument();
    expect(screen.queryByText("Đang tải…")).not.toBeInTheDocument();
  });

  it("đang đăng nhập mà clear() phiên thì về /login và không gọi /auth/refresh", async () => {
    useAuth.getState().setAccessToken("t");
    useAuth.getState().setUser(student);
    renderGuard();
    expect(await screen.findByText("NỘI DUNG BẢO VỆ")).toBeInTheDocument();

    act(() => {
      useAuth.getState().clear();
    });

    expect(await screen.findByText("TRANG LOGIN")).toBeInTheDocument();
    expect(calls.filter((c) => c === "/auth/refresh")).toHaveLength(0);
  });
});

describe("AppLayout đăng xuất", () => {
  it("bấm đăng xuất gọi POST /auth/logout và xóa sạch cache React Query", async () => {
    useAuth.getState().setAccessToken("t");
    useAuth.getState().setUser(student);
    let logoutMethod = "";
    routes["/auth/logout"] = (init) => {
      logoutMethod = init.method ?? "";
      return new Response(null, { status: 204 });
    };

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    qc.setQueryData(["scenarios"], [{ id: "s1", title: "Lab cũ" }]);

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/login" element={<div>TRANG LOGIN</div>} />
            <Route element={<AppLayout />}>
              <Route path="/" element={<div>DASHBOARD</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: /Đăng xuất/ }));
    expect(await screen.findByText("TRANG LOGIN")).toBeInTheDocument();
    expect(calls).toContain("/auth/logout");
    expect(logoutMethod).toBe("POST");
    expect(qc.getQueryData(["scenarios"])).toBeUndefined();
  });
});

describe("Đăng xuất đồng thời với refresh", () => {
  it("chờ refresh cùng tab và bỏ qua access token của response đến muộn", async () => {
    useAuth.getState().setAccessToken("cu");
    let respond!: (response: Response) => void;
    routes["/auth/refresh"] = () => new Promise((resolve) => { respond = resolve; });
    routes["/auth/logout"] = () => new Response(null, { status: 204 });

    const refresh = refreshSession();
    const done = logout();
    expect(logout()).toBe(done);
    expect(await refreshSession()).toBe("unauthorized");
    expect(calls).toEqual(["/auth/refresh"]);
    respond(json(200, { access_token: "moi" }));

    await expect(refresh).resolves.toBe("unauthorized");
    await done;
    expect(calls).toEqual(["/auth/refresh", "/auth/logout"]);
    expect(useAuth.getState().accessToken).toBeNull();
  });

  it("dùng khóa refresh ở cùng origin cho yêu cầu logout", async () => {
    let release!: () => void;
    const occupied = new Promise<void>((resolve) => { release = resolve; });
    const request = vi.fn(async (_name: string, work: () => Promise<unknown>) => {
      await occupied;
      return work();
    });
    vi.stubGlobal("navigator", { locks: { request } });
    routes["/auth/logout"] = () => new Response(null, { status: 204 });

    const done = logout();
    await vi.waitFor(() => expect(request).toHaveBeenCalledWith("cr-refresh", expect.any(Function)));
    expect(calls).toEqual([]);
    release();
    await done;
    expect(calls).toEqual(["/auth/logout"]);
  });

  it("xóa phiên trong bộ nhớ khi gửi logout bị lỗi mạng", async () => {
    useAuth.getState().setAccessToken("cu");
    useAuth.getState().setUser(student);
    routes["/auth/logout"] = () => { throw new TypeError("Failed to fetch"); };
    await expect(logout()).resolves.toBeUndefined();
    expect(useAuth.getState().accessToken).toBeNull();
    expect(useAuth.getState().user).toBeNull();
  });
});
