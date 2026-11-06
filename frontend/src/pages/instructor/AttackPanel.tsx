import { useQuery } from "@tanstack/react-query";
import { Crosshair } from "lucide-react";
import { api } from "../../api/client";
import { useRunAttack } from "../../api/hooks";
import type { AttackCatalogItem } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";

/**
 * Attack injection (Step 7) — chỉ instructor/admin. Bấm để chạy script trong node attacker;
 * output stream về qua WS (attack.output). TODO(SEC): hiển thị output realtime + IDS alerts.
 */
export default function AttackPanel({ sandboxId }: { sandboxId: string }) {
  const catalog = useQuery({
    queryKey: ["attacks", sandboxId],
    queryFn: () => api<AttackCatalogItem[]>(`/sandboxes/${sandboxId}/attacks`),
  });
  const run = useRunAttack(sandboxId);
  return (
    <div className="card space-y-2">
      <h3 className="flex items-center gap-2 font-semibold text-rose-400">
        <Crosshair size={16} /> Red Team
      </h3>
      <ApiErrorBox error={catalog.error ?? run.error} />
      {catalog.data?.map((a) => (
        <div key={a.key} className="flex items-center justify-between text-sm">
          <div>
            <div>{a.title}</div>
            <div className="text-xs text-slate-500">{a.mitre} · từ {a.source_node}</div>
          </div>
          <button className="btn-danger" disabled={run.isPending} onClick={() => run.mutate(a.key)}>
            Run
          </button>
        </div>
      ))}
    </div>
  );
}
