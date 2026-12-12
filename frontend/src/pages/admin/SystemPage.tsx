import { Trash2 } from "lucide-react";
import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import ApiErrorBox from "../../components/ApiErrorBox";
import ConfirmDialog from "../../components/ui/ConfirmDialog";
import { SkeletonRows } from "../../components/ui/EmptyState";
import PageHeader from "../../components/ui/PageHeader";
import { appendPoint, appMemMb, HISTORY, RAM_BUDGET_MB, type Point, type Stats } from "./systemStats";

type Job = components["schemas"]["JobAccepted"];

/**
 * Admin › System (Step 9, A14): tài nguyên host + tài nguyên sandbox + nút dọn tài nguyên mồ côi.
 * CPU là số của cả host; RAM chỉ tính container của Cyber Range (nền tảng + node sandbox), không tính
 * process khác trên máy. RAM, container/bridge/veth do worker đo mỗi 10 s.
 */
type SystemView = { stats: Stats; history: Point[] };

export default function SystemPage() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["system"],
    // Lịch sử cho biểu đồ nằm luôn trong cache của query: mỗi lần poll nối thêm 1 điểm vào bản trước.
    queryFn: async (): Promise<SystemView> => {
      const stats = await api<Stats>("/admin/system");
      const prev = qc.getQueryData<SystemView>(["system"])?.history ?? [];
      return { stats, history: appendPoint(prev, stats) };
    },
    refetchInterval: 5_000,
  });

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <PageHeader title="System" description="Host resources, sandbox footprint and orphaned-resource cleanup. Refreshes every 5 seconds." />
      <ApiErrorBox error={q.error} />
      {q.isPending && <SkeletonRows rows={2} className="h-32" />}
      {q.data && <StatsView data={q.data.stats} history={q.data.history} />}
      <CleanupPanel />
    </div>
  );
}

export function StatsView({ data, history }: { data: Stats; history: Point[] }) {
  const appMem = appMemMb(data);
  const stale = data.snapshot_age_s == null || data.snapshot_age_s > 30;
  const n = (v: number | null | undefined) => (v == null ? "—" : v);
  return (
    <div className="space-y-4">
      {(data.blocked_sandbox_cleanups ?? 0) > 0 && (
        <p role="status" className="notice notice-warn">
          <span>
            {data.blocked_sandbox_cleanups} sandbox(es) need cleanup.{" "}
            <Link className="font-medium underline" to="/instructor/sandboxes?cleanup_blocked=true">Open sandbox list</Link>
          </span>
        </p>
      )}
      {stale && (
        <p className="notice notice-warn text-xs" role="status">
          <span>
            No fresh data from the worker
            {data.snapshot_age_s != null && ` (updated ${data.snapshot_age_s.toFixed(0)} s ago)`} —
            check the worker container.
          </span>
        </p>
      )}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="card space-y-3">
          <div className="flex items-baseline justify-between gap-3">
            <span className="font-mono text-[11px] uppercase tracking-wider text-subtle">CPU (whole host)</span>
            <span className="font-mono text-2xl font-bold tabular text-fg">{data.cpu_percent.toFixed(1)}%</span>
          </div>
          <Sparkline values={history.map((h) => h.cpu)} color="#74e4ca" label="CPU, last 5 min" />
          <div className="font-mono text-xs text-subtle">
            load avg: {data.load_avg.map((x) => x.toFixed(2)).join(" · ")}
          </div>
        </div>
        <div className="card space-y-3">
          <div className="flex items-baseline justify-between gap-3">
            <span className="font-mono text-[11px] uppercase tracking-wider text-subtle">RAM (Cyber Range)</span>
            <span className="font-mono text-2xl font-bold tabular text-fg">{appMem == null ? "—" : `${appMem} MB`}</span>
          </div>
          <Sparkline values={history.map((h) => h.mem)} color="#a4b1cd" label="RAM, last 5 min" />
          <div className="font-mono text-xs text-subtle">
            {appMem == null
              ? "no data from the worker yet"
              : `platform ${data.app_mem_platform_mb} MB · sandboxes ${data.app_mem_sandboxes_mb} MB · ` +
                `${((100 * appMem) / RAM_BUDGET_MB).toFixed(0)}% of the 2.5 GB budget`}
          </div>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Sandbox active" value={data.active_sandboxes} />
        <Stat
          label="Containers (running / total)"
          value={
            data.containers == null ? "—" : `${n(data.containers_running)} / ${data.containers}`
          }
        />
        <Stat label="Bridges" value={n(data.bridges)} />
        <Stat label="veth" value={n(data.veths)} />
      </div>
      <p className="text-sm text-muted">Sandboxes holding quota: {data.reserved_sandboxes ?? data.active_sandboxes}</p>
    </div>
  );
}

function CleanupPanel() {
  const [storage, setStorage] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const m = useMutation({
    mutationFn: () =>
      api<Job>("/admin/cleanup", { method: "POST", body: { prune_storage: storage } }),
  });
  return (
    <section className="card space-y-4">
      <div className="space-y-1">
        <h2 className="panel-title"><Trash2 size={16} aria-hidden="true" /> Clean up orphaned resources</h2>
        <p className="max-w-[70ch] text-sm text-muted">
          Removes containers / veths / bridges / iptables rules of sandboxes no longer in the database (the
          worker also runs this every 10 minutes).
        </p>
      </div>
      <label className="check">
        <input type="checkbox" checked={storage} onChange={(e) => setStorage(e.target.checked)} />
        <span>
          Also clean Docker storage (&lt;none&gt; images + build cache; never removes node images or
          volumes)
        </span>
      </label>
      <div className="flex items-center gap-3">
        <button className="btn-danger" disabled={m.isPending} onClick={() => setConfirmOpen(true)}>
          {m.isPending ? "Sending…" : "Cleanup"}
        </button>
        {m.data && <span className="text-xs text-muted">Queued job {m.data.job_id}</span>}
      </div>
      <ApiErrorBox error={m.error} />
      <ConfirmDialog
        open={confirmOpen}
        title="Run orphaned resource cleanup?"
        description={
          storage
            ? "Removes orphaned containers/networks and prunes dangling Docker images and build cache."
            : "Removes orphaned containers, veths, bridges, and iptables rules not tracked in the database."
        }
        confirmLabel="Run cleanup"
        tone="danger"
        pending={m.isPending}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => {
          setConfirmOpen(false);
          m.mutate();
        }}
      />
    </section>
  );
}

/** Biểu đồ đường tối giản bằng SVG (0–100%), không cần thư viện chart. */
export function Sparkline({
  values,
  color,
  label,
}: {
  values: number[];
  color: string;
  label: string;
}) {
  const w = 300;
  const h = 48;
  if (values.length < 2) {
    return (
      <div className="flex h-12 items-center rounded-control bg-canvas px-3 text-xs text-subtle">
        collecting data…
      </div>
    );
  }
  const step = w / (HISTORY - 1);
  const offset = (HISTORY - values.length) * step;
  const pts = values
    .map(
      (v, i) =>
        `${(offset + i * step).toFixed(1)},${(h - (Math.min(Math.max(v, 0), 100) / 100) * h).toFixed(1)}`,
    )
    .join(" ");
  const first = offset.toFixed(1);
  const last = (offset + (values.length - 1) * step).toFixed(1);
  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      preserveAspectRatio="none"
      className="h-12 w-full rounded-control border border-line bg-canvas"
      role="img"
      aria-label={label}
    >
      <line x1="0" y1={h / 2} x2={w} y2={h / 2} stroke="#232f42" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      <polygon points={`${first},${h} ${pts} ${last},${h}`} fill={color} fillOpacity="0.1" />
      <polyline
        points={pts}
        fill="none"
        stroke={color}
        strokeWidth="2"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="card">
      <div className="font-mono text-[11px] uppercase tracking-wider text-subtle">{label}</div>
      <div className="mt-1.5 font-mono text-2xl font-bold tabular text-fg">{value}</div>
    </div>
  );
}
