import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import ApiErrorBox from "../../components/ApiErrorBox";

type Stats = components["schemas"]["SystemStats"];

/** TODO(NET) [Step 9]: biểu đồ RAM/CPU theo thời gian + nút cleanup orphan. */
export default function SystemPage() {
  const q = useQuery({
    queryKey: ["system"],
    queryFn: () => api<Stats>("/admin/system"),
    refetchInterval: 5_000,
  });
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">System</h1>
      <ApiErrorBox error={q.error} />
      {q.data && (
        <div className="grid grid-cols-3 gap-4">
          <Stat label="CPU" value={`${q.data.cpu_percent.toFixed(1)}%`} />
          <Stat label="RAM" value={`${q.data.mem_used_mb} / ${q.data.mem_total_mb} MB`} />
          <Stat label="Sandbox active" value={q.data.active_sandboxes} />
          <Stat label="Containers" value={q.data.containers} />
          <Stat label="Bridges" value={q.data.bridges} />
        </div>
      )}
    </div>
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
