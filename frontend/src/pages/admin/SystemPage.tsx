import { Link } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import ApiErrorBox from "../../components/ApiErrorBox";

type Stats = components["schemas"]["SystemStats"];
type Job = components["schemas"]["JobAccepted"];

const HISTORY = 60; // 60 mẫu x 5 s = 5 phút
const RAM_BUDGET_MB = 2560; // spec: RAM idle < 2.5 GB

/** RAM Cyber Range đang dùng (MB); null khi worker chưa gửi snapshot. */
function appMemMb(stats: Stats): number | null {
  if (stats.app_mem_platform_mb == null || stats.app_mem_sandboxes_mb == null) return null;
  return stats.app_mem_platform_mb + stats.app_mem_sandboxes_mb;
}

/**
 * Admin › System (Step 9, A14): tài nguyên host + tài nguyên sandbox + nút dọn tài nguyên mồ côi.
 * CPU là số của cả host; RAM chỉ tính container của Cyber Range (nền tảng + node sandbox), không tính
 * process khác trên máy. RAM, container/bridge/veth do worker đo mỗi 10 s.
 */
type Point = { cpu: number; mem: number };
type SystemView = { stats: Stats; history: Point[] };

export default function SystemPage() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["system"],
    // Lịch sử cho biểu đồ nằm luôn trong cache của query: mỗi lần poll nối thêm 1 điểm vào bản trước.
    queryFn: async (): Promise<SystemView> => {
      const stats = await api<Stats>("/admin/system");
      const prev = qc.getQueryData<SystemView>(["system"])?.history ?? [];
      const mem = (100 * (appMemMb(stats) ?? 0)) / RAM_BUDGET_MB;
      return { stats, history: [...prev.slice(-(HISTORY - 1)), { cpu: stats.cpu_percent, mem }] };
    },
    refetchInterval: 5_000,
  });

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">System</h1>
      <ApiErrorBox error={q.error} />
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
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="card space-y-2">
          <div className="flex items-baseline justify-between">
            <span className="text-xs text-slate-500">CPU (cả host)</span>
            <span className="text-2xl font-semibold">{data.cpu_percent.toFixed(1)}%</span>
          </div>
          <Sparkline values={history.map((h) => h.cpu)} color="#22d3ee" label="CPU 5 phút" />
          <div className="text-xs text-slate-500">
            load avg: {data.load_avg.map((x) => x.toFixed(2)).join(" · ")}
          </div>
        </div>
        <div className="card space-y-2">
          <div className="flex items-baseline justify-between">
            <span className="text-xs text-slate-500">RAM (Cyber Range)</span>
            <span className="text-2xl font-semibold">{appMem == null ? "—" : `${appMem} MB`}</span>
          </div>
          <Sparkline values={history.map((h) => h.mem)} color="#a78bfa" label="RAM 5 phút" />
          <div className="text-xs text-slate-500">
            {appMem == null
              ? "chưa có số liệu từ worker"
              : `nền tảng ${data.app_mem_platform_mb} MB · sandbox ${data.app_mem_sandboxes_mb} MB · ` +
                `${((100 * appMem) / RAM_BUDGET_MB).toFixed(0)}% ngân sách 2.5 GB`}
          </div>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Sandbox active" value={data.active_sandboxes} />
        <Stat
          label="Containers (chạy / tổng)"
          value={
            data.containers == null ? "—" : `${n(data.containers_running)} / ${data.containers}`
          }
        />
        <Stat label="Bridges" value={n(data.bridges)} />
        <Stat label="veth" value={n(data.veths)} />
      </div>
      <p className="text-sm text-slate-400">Sandbox giữ quota: {data.reserved_sandboxes ?? data.active_sandboxes}</p>
      {(data.blocked_sandbox_cleanups ?? 0) > 0 && (
        <p role="status" className="text-amber-300">
          {data.blocked_sandbox_cleanups} sandbox cần dọn lại.{" "}
          <Link className="underline" to="/instructor/sandboxes?cleanup_blocked=true">Mở danh sách sandbox</Link>
        </p>
      )}
      {stale && (
        <p className="text-xs text-amber-400" role="status">
          Chưa có số liệu mới từ worker
          {data.snapshot_age_s != null && ` (cập nhật ${data.snapshot_age_s.toFixed(0)} s trước)`} —
          kiểm tra container worker.
        </p>
      )}
    </div>
  );
}

function CleanupPanel() {
  const [storage, setStorage] = useState(false);
  const m = useMutation({
    mutationFn: () =>
      api<Job>("/admin/cleanup", { method: "POST", body: { prune_storage: storage } }),
  });
  return (
    <div className="card space-y-3">
      <div>
        <div className="font-medium">Dọn tài nguyên mồ côi</div>
        <p className="text-xs text-slate-500">
          Xóa container / veth / bridge / rule iptables của sandbox không còn trong DB (worker cũng
          tự chạy mỗi 10 phút).
        </p>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={storage} onChange={(e) => setStorage(e.target.checked)} />
        Dọn cả storage Docker (image &lt;none&gt; + build cache; không xóa image node, không xóa
        volume)
      </label>
      <div className="flex items-center gap-3">
        <button className="btn-danger" disabled={m.isPending} onClick={() => m.mutate()}>
          {m.isPending ? "Đang gửi..." : "Cleanup"}
        </button>
        {m.data && <span className="text-xs text-slate-400">Đã xếp hàng job {m.data.job_id}</span>}
      </div>
      <ApiErrorBox error={m.error} />
    </div>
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
    return <div className="h-12 text-xs text-slate-600">đang thu thập số liệu…</div>;
  }
  const step = w / (HISTORY - 1);
  const offset = (HISTORY - values.length) * step;
  const pts = values
    .map(
      (v, i) =>
        `${(offset + i * step).toFixed(1)},${(h - (Math.min(Math.max(v, 0), 100) / 100) * h).toFixed(1)}`,
    )
    .join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-12 w-full" role="img" aria-label={label}>
      <polyline points={pts} fill="none" stroke={color} strokeWidth="2" />
    </svg>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="card">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="text-2xl font-semibold">{value}</div>
    </div>
  );
}
