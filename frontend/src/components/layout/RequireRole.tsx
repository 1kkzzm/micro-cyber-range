import { useEffect, useRef, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router";
import { refreshSession, type RefreshResult } from "../../api/client";
import { useMe } from "../../api/hooks";
import type { Role } from "../../api/types";
import { useAuth } from "../../store/auth";
import ApiErrorBox from "../ApiErrorBox";

type Boot = "pending" | RefreshResult;

function Retry({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="space-y-3 p-8 text-slate-300">
      <p>{message}</p>
      <button className="btn-primary" onClick={onRetry}>
        Thử lại
      </button>
    </div>
  );
}

/**
 * Bảo vệ route.
 * - Chưa có access token (vừa tải lại trang): thử /auth/refresh một lần bằng cookie.
 *   401 thì về /login; lỗi mạng/503 thì hiện nút thử lại, không đá người dùng ra.
 * - Có token nhưng chưa có user: gọi /auth/me; lỗi thì hiện lỗi + thử lại.
 * - Sai role: về dashboard.
 */
export default function RequireRole({ roles }: { roles?: Role[] }) {
  const { accessToken, user, setUser } = useAuth();
  const location = useLocation();
  const [boot, setBoot] = useState<Boot>(accessToken ? "ok" : "pending");
  const started = useRef(false);
  const me = useMe(!!accessToken && !user);

  useEffect(() => {
    // Chỉ refresh khi mới khởi động (boot === "pending"); tránh gọi lặp khi logout hoặc clear().
    if (boot !== "pending" || accessToken || started.current) return;
    started.current = true;
    void refreshSession().then(setBoot);
  }, [accessToken, boot]);

  useEffect(() => {
    if (me.data) setUser(me.data);
  }, [me.data, setUser]);

  const retryRefresh = () => {
    setBoot("pending");
    void refreshSession().then(setBoot);
  };

  if (!accessToken) {
    if (boot === "pending") return <div className="p-8 text-slate-400">Đang tải…</div>;
    if (boot === "unavailable") {
      return (
        <Retry message="Không kết nối được máy chủ để khôi phục phiên." onRetry={retryRefresh} />
      );
    }
    return <Navigate to="/login" state={{ from: location }} replace />;
  }
  if (!user) {
    if (me.isError) {
      return (
        <div className="space-y-3 p-8">
          <ApiErrorBox error={me.error} />
          <button className="btn-primary" onClick={() => void me.refetch()}>
            Thử lại
          </button>
        </div>
      );
    }
    return <div className="p-8 text-slate-400">Đang tải…</div>;
  }
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />;
  return <Outlet />;
}
