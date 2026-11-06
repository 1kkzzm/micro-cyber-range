import { useEffect } from "react";
import { Navigate, Outlet, useLocation } from "react-router";
import { useMe } from "../../api/hooks";
import type { Role } from "../../api/types";
import { useAuth } from "../../store/auth";

/** Bảo vệ route: chưa đăng nhập -> /login; sai role -> về dashboard. */
export default function RequireRole({ roles }: { roles?: Role[] }) {
  const { accessToken, user, setUser } = useAuth();
  const location = useLocation();
  const me = useMe(!!accessToken && !user);

  useEffect(() => {
    if (me.data) setUser(me.data);
  }, [me.data, setUser]);

  if (!accessToken) return <Navigate to="/login" state={{ from: location }} replace />;
  if (!user) return <div className="p-8 text-slate-400">Đang tải…</div>;
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />;
  return <Outlet />;
}
