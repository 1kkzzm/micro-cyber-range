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
    <div className="flex h-screen">
      <aside className="flex w-56 flex-col border-r border-slate-800 bg-slate-900/60">
        <div className="flex items-center gap-2 px-4 py-4 font-semibold text-cyan-400">
          <Network size={20} /> Micro Cyber Range
        </div>
        <nav className="flex-1 space-y-1 px-2">
          {NAV.filter((n) => !n.roles || (user && n.roles.includes(user.role))).map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) =>
                clsx(
                  "flex items-center gap-2 rounded-md px-3 py-2 text-sm",
                  isActive ? "bg-slate-800 text-white" : "text-slate-400 hover:bg-slate-800/60",
                )
              }
            >
              <n.icon size={16} /> {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-slate-800 p-3 text-sm">
          <div className="truncate text-slate-300">{user?.username}</div>
          <div className="text-xs text-slate-500">{user?.role}</div>
          <button
            className="btn-ghost mt-2 w-full justify-center"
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
      <main className="flex-1 overflow-auto p-6">
        <Outlet />
      </main>
    </div>
  );
}
