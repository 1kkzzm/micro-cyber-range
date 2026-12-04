import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  BookOpen,
  LayoutDashboard,
  LogOut,
  Network,
  Server,
  Shield,
  Trophy,
  Users,
} from "lucide-react";
import { NavLink, Outlet, useNavigate } from "react-router";
import { logout } from "../../api/client";
import type { Role } from "../../api/types";
import { useAuth } from "../../store/auth";

const NAV: { to: string; label: string; icon: typeof Network; roles?: Role[] }[] = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/scoreboard", label: "Scoreboard", icon: Trophy },
  {
    to: "/instructor/scenarios",
    label: "Scenarios",
    icon: BookOpen,
    roles: ["instructor", "admin"],
  },
  { to: "/instructor/sandboxes", label: "Sandboxes", icon: Server, roles: ["instructor", "admin"] },
  { to: "/admin/users", label: "Users", icon: Users, roles: ["admin"] },
  { to: "/admin/system", label: "System", icon: Shield, roles: ["admin"] },
];

export default function AppLayout() {
  const user = useAuth((s) => s.user);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  return (
    <div className="flex h-dvh flex-col md:flex-row">
      <aside className="grid shrink-0 grid-cols-[minmax(0,1fr)_auto] border-b border-slate-800 bg-slate-900/60 md:flex md:w-56 md:flex-col md:border-r md:border-b-0">
        <div className="flex items-center gap-2 px-3 py-2 md:px-4 md:py-4 font-semibold text-cyan-400">
          <Network size={20} /> Micro Cyber Range
        </div>
        <nav aria-label="Điều hướng chính" className="col-span-2 row-start-2 flex gap-1 overflow-x-auto px-2 pb-1 md:block md:flex-1 md:space-y-1">
          {NAV.filter((n) => !n.roles || (user && n.roles.includes(user.role))).map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) =>
                clsx(
                  "flex min-h-11 shrink-0 items-center gap-2 rounded-md px-3 py-2 text-sm",
                  isActive ? "bg-slate-800 text-white" : "text-slate-400 hover:bg-slate-800/60",
                )
              }
            >
              <n.icon size={16} /> {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="col-start-2 row-start-1 px-2 text-sm md:border-t md:border-slate-800 md:p-3">
          <div className="hidden truncate text-slate-300 md:block">{user?.username}</div>
          <div className="hidden text-xs text-slate-400 md:block">{user?.role}</div>
          <button
            className="btn-ghost min-h-11 w-full justify-center md:mt-2"
            onClick={async () => {
              await logout();
              // Xóa cache phiên cũ để không lộ dữ liệu nếu người khác đăng nhập lại trên cùng tab.
              queryClient.clear();
              navigate("/login");
            }}
          >
            <LogOut size={14} /> Đăng xuất
          </button>
        </div>
      </aside>
      <main className="min-h-0 min-w-0 flex-1 overflow-auto p-3 md:p-6">
        <Outlet />
      </main>
    </div>
  );
}
