import { useQueryClient } from "@tanstack/react-query";
import { Crosshair, Loader2, Network, Server, ShieldAlert, Terminal } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { AccessToken, User } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import BrandMark from "../components/ui/BrandMark";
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
    <div className="grid min-h-[100dvh] lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <section
        aria-hidden="true"
        className="graph-canvas relative hidden flex-col justify-center overflow-hidden border-r border-line p-10 xl:p-14 lg:flex"
      >
        <RangeShowcase />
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

/** Crisp tactical overview of an active isolated sandbox topology + telemetry stream. */
function RangeShowcase() {
  return (
    <div className="mx-auto w-full max-w-xl space-y-6">
      <div className="space-y-2.5">
        <div className="inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-wider text-subtle">
          <span className="inline-block size-2 rounded-[2px] bg-accent" />
          ISOLATED CYBER RANGE // LIVE LABS
        </div>
        <h2 className="text-2xl font-bold tracking-tight text-fg xl:text-[1.75rem]">
          Real networks. Isolated sandboxes.
        </h2>
        <p className="max-w-md text-sm text-muted">
          Multi-subnet routing, passive Suricata IDS mirrors, adversary campaigns, and browser consoles in isolated per-student network namespaces.
        </p>
      </div>

      <div className="overflow-hidden rounded-panel border border-line bg-surface">
        <div className="flex items-center justify-between border-b border-line bg-raised/60 px-4 py-2.5">
          <div className="flex items-center gap-2 font-mono text-xs text-muted">
            <Terminal size={13} className="text-accent" />
            <span>lab://ospf-ids-triage</span>
          </div>
          <span className="badge badge-ok">
            <span className="badge-dot" />
            RUNNING
          </span>
        </div>

        <div className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 p-4 sm:p-5">
          <div className="space-y-2">
            <div className="font-mono text-[10px] uppercase tracking-wider text-subtle">
              LAN-A · 10.20.1.0/24
            </div>
            <div className="rounded-control border border-line bg-canvas px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-semibold text-fg">h1</span>
                <Terminal size={12} className="text-subtle" />
              </div>
              <div className="mt-0.5 font-mono text-[11px] text-subtle">10.20.1.10</div>
            </div>
            <div className="rounded-control border border-bad/40 bg-canvas px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-semibold text-bad">red</span>
                <Crosshair size={12} className="text-bad" />
              </div>
              <div className="mt-0.5 font-mono text-[11px] text-subtle">10.20.1.66</div>
            </div>
          </div>

          <div className="hidden h-px w-5 bg-line-strong sm:block" />

          <div className="rounded-control border border-line-strong border-t-2 border-t-accent bg-raised px-3.5 py-3 text-center">
            <Network size={16} className="mx-auto text-accent" />
            <div className="mt-1.5 font-mono text-xs font-semibold text-fg">r1</div>
            <div className="font-mono text-[11px] text-subtle">OSPF Core</div>
          </div>

          <div className="hidden h-px w-5 bg-line-strong sm:block" />

          <div className="space-y-2">
            <div className="font-mono text-[10px] uppercase tracking-wider text-subtle">
              LAN-B · 10.20.2.0/24
            </div>
            <div className="rounded-control border border-line bg-canvas px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-semibold text-fg">web</span>
                <Server size={12} className="text-subtle" />
              </div>
              <div className="mt-0.5 font-mono text-[11px] text-subtle">10.20.2.10</div>
            </div>
            <div className="rounded-control border border-warn/40 bg-canvas px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-semibold text-warn">ids</span>
                <ShieldAlert size={12} className="text-warn" />
              </div>
              <div className="mt-0.5 font-mono text-[11px] text-subtle">tc mirror</div>
            </div>
          </div>
        </div>

        <div className="space-y-1 border-t border-line bg-canvas px-4 py-3 font-mono text-[11px] text-muted">
          <div className="flex items-center gap-2">
            <span className="text-accent">[ok]</span>
            <span>netns + linux-bridge provisioned in 0.6s</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-accent">[ok]</span>
            <span>tc mirred active -&gt; ids:eth1 (passive sensor)</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-warn">[ids]</span>
            <span>sid:9000004 alert ingested -&gt; eve.json</span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-4 border-t border-line pt-4">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-wider text-subtle">Isolation</div>
          <div className="mt-0.5 text-xs font-medium text-fg">Linux netns &amp; bridge</div>
        </div>
        <div>
          <div className="font-mono text-[10px] uppercase tracking-wider text-subtle">Telemetry</div>
          <div className="mt-0.5 text-xs font-medium text-fg">Suricata IDS mirror</div>
        </div>
        <div>
          <div className="font-mono text-[10px] uppercase tracking-wider text-subtle">Consoles</div>
          <div className="mt-0.5 text-xs font-medium text-fg">WebTTY · VNC · SSH</div>
        </div>
      </div>
    </div>
  );
}
