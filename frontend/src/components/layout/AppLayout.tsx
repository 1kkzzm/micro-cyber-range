import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  BookOpen,
  FileSearch,
  Flag,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Map,
  Server,
  Shield,
  Trophy,
  Users,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router";
import { logout } from "../../api/client";
import type { Role } from "../../api/types";
import { useAuth } from "../../store/auth";
import BrandMark from "../ui/BrandMark";
import ChangePasswordModal from "../ui/ChangePasswordModal";

type NavItem = { to: string; label: string; icon: typeof Server; roles?: Role[] };

const NAV: { heading: string; items: NavItem[] }[] = [
  {
    heading: "Workspace",
    items: [
      { to: "/", label: "Dashboard", icon: LayoutDashboard },
      { to: "/learning-path", label: "Learning path", icon: Map, roles: ["student"] },
      { to: "/challenges", label: "Challenges", icon: Flag, roles: ["student"] },
      { to: "/scoreboard", label: "Scoreboard", icon: Trophy },
    ],
  },
  {
    heading: "Instructor",
    items: [
      {
        to: "/instructor/scenarios",
        label: "Scenarios",
        icon: BookOpen,
        roles: ["instructor", "admin"],
      },
      {
        to: "/instructor/sandboxes",
        label: "Sandboxes",
        icon: Server,
        roles: ["instructor", "admin"],
      },
    ],
  },
  {
    heading: "Administration",
    items: [
      { to: "/admin/users", label: "Users", icon: Users, roles: ["admin"] },
      { to: "/admin/system", label: "System", icon: Shield, roles: ["admin"] },
      { to: "/admin/audit", label: "Audit log", icon: FileSearch, roles: ["admin"] },
    ],
  },
];

export default function AppLayout() {
  const user = useAuth((s) => s.user);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [signingOut, setSigningOut] = useState(false);
  const [changingPassword, setChangingPassword] = useState(false);
  const sections = NAV.map((section) => ({
    ...section,
    items: section.items.filter((n) => !n.roles || (user && n.roles.includes(user.role))),
  })).filter((section) => section.items.length > 0);

  return (
    <div className="flex min-h-[100dvh] flex-col md:h-[100dvh] md:flex-row">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-control focus:bg-accent-strong focus:px-3 focus:py-2 focus:font-semibold focus:text-accent-fg"
      >
        Skip to content
      </a>
      <aside className="flex flex-wrap items-center border-b border-line bg-sidebar md:w-60 md:flex-none md:flex-col md:items-stretch md:flex-nowrap md:border-b-0 md:border-r">
        <div className="order-1 flex items-center gap-2.5 px-4 py-3 md:border-b md:border-line md:py-4">
          <BrandMark size={28} />
          <span className="font-semibold leading-tight tracking-tight">Micro Cyber Range</span>
        </div>
        <nav
          aria-label="Main"
          className="order-3 flex w-full gap-1 overflow-x-auto px-2 pb-2 md:order-2 md:w-auto md:flex-1 md:flex-col md:gap-0 md:overflow-y-auto md:py-3 md:pb-0"
        >
          {sections.map((section) => (
            <div key={section.heading} className="flex gap-1 md:flex-col md:pb-4">
              <div className="hidden px-3 pb-1.5 pt-1 font-mono text-[11px] font-medium uppercase tracking-wider text-subtle md:block">
                {section.heading}
              </div>
              {section.items.map((n) => (
                <NavLink
                  key={n.to}
                  to={n.to}
                  end={n.to === "/"}
                  className={({ isActive }) =>
                    clsx(
                      "flex items-center gap-2.5 whitespace-nowrap rounded-control border-l-2 px-3 py-2 text-sm font-medium transition-colors duration-150",
                      isActive
                        ? "border-accent bg-raised text-fg"
                        : "border-transparent text-muted hover:bg-raised/50 hover:text-fg",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      <n.icon size={16} className={isActive ? "text-accent" : "text-subtle"} />{" "}
                      {n.label}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="order-2 ml-auto flex items-center gap-2 px-3 py-2 md:order-3 md:ml-0 md:flex-col md:items-stretch md:border-t md:border-line md:p-3">
          <div className="hidden min-w-0 md:block">
            <div className="truncate text-sm font-medium">{user?.username}</div>
            <div className="font-mono text-[11px] uppercase tracking-wider text-subtle">{user?.role}</div>
          </div>
          <button
            type="button"
            className="btn-ghost btn-sm md:w-full"
            onClick={() => setChangingPassword(true)}
          >
            <KeyRound size={14} aria-hidden="true" /> Password
          </button>
          <button
            type="button"
            className="btn-ghost btn-sm md:w-full"
            disabled={signingOut}
            onClick={async () => {
              if (signingOut) return;
              setSigningOut(true);
              try {
                await logout();
                // Xóa cache phiên cũ để không lộ dữ liệu nếu người khác đăng nhập lại trên cùng tab.
                queryClient.clear();
                navigate("/login");
              } finally {
                setSigningOut(false);
              }
            }}
          >
            <LogOut size={14} /> {signingOut ? "Signing out…" : "Log out"}
          </button>
        </div>
      </aside>
      <main id="main" tabIndex={-1} className="min-w-0 flex-1 overflow-auto p-4 outline-none md:p-6">
        <Outlet />
      </main>
      <ChangePasswordModal open={changingPassword} onClose={() => setChangingPassword(false)} />
    </div>
  );
}
