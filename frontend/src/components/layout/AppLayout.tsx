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
  Menu,
  X,
  Server,
  Shield,
  Trophy,
  Users,
} from "lucide-react";
import { useRef, useState } from "react";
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
      { to: "/", label: "My labs", icon: LayoutDashboard },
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
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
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
      <aside
        className="flex flex-col border-b border-line bg-sidebar md:w-60 md:flex-none md:border-b-0 md:border-r"
        onKeyDown={(e) => {
          if (e.key === "Escape" && menuOpen) {
            setMenuOpen(false);
            menuButton.current?.focus();
          }
        }}
      >
        <div className="flex items-center gap-2.5 px-4 py-2 md:py-5">
          <BrandMark size={28} />
          <span className="font-semibold leading-tight tracking-tight">Micro Cyber Range</span>
          <button
            type="button"
            className="ml-auto grid size-10 place-items-center rounded-control hover:bg-raised md:hidden"
            aria-label={menuOpen ? "Close navigation" : "Open navigation"}
            aria-expanded={menuOpen}
            aria-controls="main-nav account-tools"
            ref={menuButton}
            onClick={() => setMenuOpen(!menuOpen)}
          >
            {menuOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
        <nav
          id="main-nav"
          aria-label="Main"
          className={clsx(
            "flex-col gap-4 overflow-y-auto px-3 pb-3 md:flex md:flex-1",
            menuOpen ? "flex" : "hidden",
          )}
        >
          {sections.map((section) => (
            <div key={section.heading} className="flex flex-col gap-1">
              {sections.length > 1 && (
                <div className="px-3 pb-1 text-xs font-medium text-subtle">{section.heading}</div>
              )}
              {section.items.map((n) => (
                <NavLink
                  key={n.to}
                  to={n.to}
                  end={n.to === "/"}
                  onClick={() => setMenuOpen(false)}
                  className={({ isActive }) =>
                    clsx(
                      "flex items-center gap-2.5 whitespace-nowrap rounded-control px-3 py-2.5 text-sm font-medium transition-colors duration-150",
                      isActive
                        ? "bg-raised text-fg"
                        : "text-muted hover:bg-raised/50 hover:text-fg",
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
        <div
          id="account-tools"
          className={clsx(
            "grid-cols-2 gap-2 border-t border-line p-4 md:grid",
            menuOpen ? "grid" : "hidden",
          )}
        >
          <div className="col-span-2 mb-1 flex min-w-0 flex-col">
            <span className="truncate font-medium">{user?.full_name || user?.username}</span>
            <span className="truncate text-xs text-muted">
              <span className="capitalize">{user?.role}</span>
              {user?.full_name && ` · @${user.username}`}
            </span>
          </div>
          <button
            type="button"
            className="btn-ghost btn-sm min-h-9 px-1"
            onClick={() => setChangingPassword(true)}
          >
            <KeyRound size={14} aria-hidden="true" /> Password
          </button>
          <button
            type="button"
            className="btn-ghost btn-sm min-h-9 px-1"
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
      <main
        id="main"
        tabIndex={-1}
        className="min-w-0 flex-1 overflow-auto p-4 outline-none md:p-6"
      >
        <Outlet />
      </main>
      <ChangePasswordModal open={changingPassword} onClose={() => setChangingPassword(false)} />
    </div>
  );
}
