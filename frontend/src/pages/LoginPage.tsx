import { useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { AccessToken, User } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import BrandMark from "../components/ui/BrandMark";
import { KIND_STYLE } from "../components/topology/graphStyle";

const KIND_ICON: Record<string, string> = { router: "R", host: "H", server: "S", attacker: "A", ids: "I" };
import { useAuth } from "../store/auth";

export default function LoginPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const { setAccessToken, setUser } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      // retry: false — sai mật khẩu cũng trả 401, không được kích hoạt refresh.
      const t = await api<AccessToken>("/auth/login", {
        method: "POST",
        body: { username, password },
        retry: false,
      });
      setAccessToken(t.access_token); // refresh token đã nằm trong cookie HttpOnly
      // Xóa sạch cache còn sót từ phiên/user cũ trước khi nạp dữ liệu mới.
      queryClient.clear();
      setUser(await api<User>("/auth/me"));
      navigate("/");
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="grid min-h-[100dvh] lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <section
        aria-hidden="true"
        className="academy-hero hidden flex-col justify-center gap-6 rounded-none border-y-0 border-l-0 lg:flex"
      >
        <div className="relative z-10 mx-auto w-[80%] max-w-xl space-y-3">
          <span className="academy-wordmark">Range Academy</span>
          <h1>Practice cybersecurity</h1>
          <p className="text-muted">CTF challenges, network labs and defense exercises for your class.</p>
        </div>
        <RangeSketch />
      </section>

      <main className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm space-y-6">
          <div className="space-y-3">
            <div className="flex items-center gap-3">
              <BrandMark size={36} />
              <span className="text-lg font-bold tracking-tight">Micro Cyber Range</span>
            </div>
            <p className="text-muted">
              Isolated network sandboxes for hands-on security training. Sign in to open your labs.
            </p>
          </div>

          <form onSubmit={submit} className="card space-y-4 p-5">
            <label className="field">
              <span className="field-label">Username</span>
              <input
                className="input"
                name="username"
                required
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoFocus
              />
            </label>
            <label className="field">
              <span className="field-label">Password</span>
              <input
                className="input"
                name="password"
                required
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <button className="btn-primary w-full" disabled={loading}>
              {loading && <Loader2 size={14} className="animate-spin" aria-hidden="true" />}
              {loading ? "Signing in…" : "Sign in"}
            </button>
            <ApiErrorBox error={error} />
          </form>
        </div>
      </main>
    </div>
  );
}

/** Decorative drawing of a small range: a router joining two LANs, an IDS tap and an attacker. */
function RangeSketch() {
  const nodes = [
    { id: "r", x: 300, y: 210, kind: "router", label: "r1" },
    { id: "h1", x: 130, y: 120, kind: "host", label: "h1" },
    { id: "h2", x: 130, y: 300, kind: "host", label: "h2" },
    { id: "s", x: 480, y: 120, kind: "server", label: "web" },
    { id: "i", x: 480, y: 300, kind: "ids", label: "ids" },
    { id: "a", x: 300, y: 40, kind: "attacker", label: "red" },
  ];
  const edges = [
    ["r", "h1"],
    ["r", "h2"],
    ["r", "s"],
    ["r", "i"],
    ["r", "a"],
  ];
  const at = (id: string) => nodes.find((n) => n.id === id)!;
  return (
    <svg viewBox="0 0 600 360" className="w-[80%] max-w-xl" role="presentation">
      {edges.map(([a, b]) => (
        <line
          key={`${a}-${b}`}
          x1={at(a).x}
          y1={at(a).y}
          x2={at(b).x}
          y2={at(b).y}
          stroke="#232f42"
          strokeWidth="2"
          strokeDasharray={b === "a" ? "5 6" : undefined}
        />
      ))}
      {nodes.map((n) => (
        <g key={n.id}>
          <circle
            cx={n.x}
            cy={n.y}
            r="22"
            fill="#141d2b"
            stroke={KIND_STYLE[n.kind].color}
            strokeWidth="2.5"
          />
          <text
            x={n.x}
            y={n.y + 4}
            textAnchor="middle"
            fontSize="12"
            fontWeight="600"
            fill={KIND_STYLE[n.kind].color}
            fontFamily="var(--font-mono)"
          >
            {KIND_ICON[n.kind]}
          </text>
          <text
            x={n.x}
            y={n.y + 42}
            textAnchor="middle"
            fontSize="12"
            fill="#a4b1cd"
            fontFamily="var(--font-mono)"
          >
            {n.label}
          </text>
        </g>
      ))}
    </svg>
  );
}
