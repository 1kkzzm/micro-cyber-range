import { useAuth } from "../store/auth";
import type { AccessToken } from "./types";

export const API_BASE = "/api/v1";

const LOC_PREFIXES = new Set(["body", "query", "path", "header"]);

/** Chuẩn hóa Pydantic 422 / array detail thành danh sách thông báo dễ đọc. */
export function formatApiDetail(detail: unknown): string[] {
  if (typeof detail === "string") return [detail];
  if (Array.isArray(detail)) {
    const items = detail
      .map((entry) => {
        if (typeof entry === "string") return entry;
        if (entry && typeof entry === "object" && "msg" in entry) {
          const item = entry as { loc?: unknown; msg?: unknown };
          const msg = typeof item.msg === "string" ? item.msg : JSON.stringify(item.msg);
          const loc = Array.isArray(item.loc)
            ? item.loc
                .map(String)
                .filter((part, index) => !(index === 0 && LOC_PREFIXES.has(part)))
                .join(".")
            : "";
          return loc ? `${loc}: ${msg}` : msg;
        }
        return JSON.stringify(entry);
      })
      .filter(Boolean);
    return items.length > 0 ? items : [JSON.stringify(detail)];
  }
  if (detail == null) return ["Request failed"];
  return [JSON.stringify(detail)];
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
  ) {
    super(formatApiDetail(detail).join("; "));
  }
}

/**
 * Kết quả làm mới phiên:
 * - ok: có access token mới;
 * - unauthorized: refresh cookie không còn hợp lệ (401) -> phiên đã bị xóa, cần đăng nhập lại;
 * - unavailable: lỗi mạng hoặc server tạm lỗi (503...) -> giữ phiên, cho người dùng thử lại.
 */
export type RefreshResult = "ok" | "unauthorized" | "unavailable";

const SESSION_LOCK = "cr-refresh";
let refreshing: Promise<RefreshResult> | null = null;
let loggingOut: Promise<void> | null = null;

async function doRefresh(): Promise<RefreshResult> {
  if (loggingOut) return "unauthorized";
  let res: Response;
  try {
    // Cookie cr_refresh (HttpOnly, Path=/api/v1/auth) được trình duyệt tự gửi kèm.
    res = await fetch(`${API_BASE}/auth/refresh`, { method: "POST", credentials: "same-origin" });
  } catch {
    return "unavailable";
  }
  if (loggingOut) return "unauthorized";
  if (res.status === 401 || res.status === 403) {
    useAuth.getState().clear();
    return "unauthorized";
  }
  if (!res.ok) return "unavailable";
  let t: Partial<AccessToken> | null;
  try {
    t = (await res.json()) as Partial<AccessToken> | null;
  } catch {
    // Proxy/server có thể trả 200 kèm HTML hoặc body rỗng; tránh reject làm RequireRole kẹt.
    return "unavailable";
  }
  if (loggingOut) return "unauthorized";
  if (!t || typeof t.access_token !== "string" || !t.access_token) return "unavailable";
  useAuth.getState().setAccessToken(t.access_token);
  return "ok";
}

/** Web Locks API: các tab tuần tự hóa thao tác refresh và logout trên cùng cookie. */
async function withSessionLock<T>(fn: () => Promise<T>): Promise<T> {
  const locks = typeof navigator === "undefined" ? undefined : navigator.locks;
  return locks ? await locks.request(SESSION_LOCK, fn) : fn();
}

/**
 * Đổi refresh cookie lấy access token mới.
 *
 * Trong một tab: mọi lời gọi đồng thời dùng chung một request. Giữa các tab: refresh token chỉ
 * dùng được một lần (server rotation) và cookie dùng chung giữa các tab, nên hai tab refresh
 * cùng lúc thì tab chậm hơn sẽ bị 401 và văng ra. Khóa `cr-refresh` bắt tab sau chờ tab trước
 * xong rồi mới gửi, lúc đó trình duyệt đã có cookie mới.
 */
export function refreshSession(): Promise<RefreshResult> {
  if (loggingOut) return Promise.resolve("unauthorized");
  refreshing ??= withSessionLock(doRefresh).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function revokeSession(): Promise<void> {
  try {
    // Chờ response refresh để gửi đúng cookie mới, kể cả khi trình duyệt thiếu Web Locks.
    await refreshing?.catch(() => undefined);
    await withSessionLock(async () => {
      await fetch(`${API_BASE}/auth/logout`, {
        method: "POST",
        credentials: "same-origin",
        keepalive: true,
      });
    });
  } catch {
    // Vẫn xóa phiên trong bộ nhớ khi không gửi được yêu cầu tới server.
  } finally {
    useAuth.getState().clear();
    loggingOut = null;
  }
}

export function logout(): Promise<void> {
  loggingOut ??= revokeSession();
  return loggingOut;
}

/**
 * fetch wrapper: gắn Bearer token, gặp 401 thì refresh một lần rồi gọi lại, ném ApiError khi lỗi.
 * `body` là object -> JSON; string -> text/plain (dùng cho YAML).
 * `retry: false` cho request không được kích hoạt refresh (vd. đăng nhập sai mật khẩu cũng 401).
 */
type RequestOptions = {
  method?: string; body?: unknown; retry?: boolean; ifMatch?: string; signal?: AbortSignal;
};

async function request(path: string, opts: RequestOptions): Promise<Response> {
  const { method = "GET", body, retry = true, ifMatch, signal } = opts;
  const headers: Record<string, string> = {};
  if (ifMatch !== undefined) headers["If-Match"] = ifMatch;
  const token = useAuth.getState().accessToken;
  if (token) headers.Authorization = `Bearer ${token}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (typeof body === "string") {
    headers["Content-Type"] = "text/plain";
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: payload,
    credentials: "same-origin",
    signal,
  });
  if (res.status === 401 && retry) {
    const result = await refreshSession();
    if (result === "ok") return request(path, { ...opts, retry: false });
    if (result === "unavailable") {
      throw new ApiError(503, "Could not refresh your session, please try again later");
    }
    // unauthorized: phiên đã bị xóa, rơi xuống ném 401 bên dưới
  }
  if (!res.ok) {
    let detail: unknown = res.statusText;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* body không phải JSON */
    }
    throw new ApiError(res.status, detail);
  }
  return res;
}

export async function apiResponse<T>(
  path: string, opts: RequestOptions = {},
): Promise<{ data: T; headers: Headers }> {
  const res = await request(path, opts);
  const data = (res.status === 204 ? undefined : await res.json()) as T;
  return { data, headers: res.headers };
}

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  return (await apiResponse<T>(path, opts)).data;
}

export async function apiBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  return (await request(path, { signal })).blob();
}
