import { useQuery } from "@tanstack/react-query";
import { Crosshair } from "lucide-react";
import { useEffect } from "react";
import { api } from "../../api/client";
import { useRunAttack } from "../../api/hooks";
import type { AttackCatalogItem, AttackRun, SandboxEvent } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";

/**
 * Attack injection (Step 7) — chỉ instructor/admin. Bấm để chạy script trong node attacker;
 * Output từ WS được gắn với run_id. Lịch sử API cung cấp output đầy đủ khi đã hoàn tất.
 */
export default function AttackPanel({ sandboxId, events }: { sandboxId: string; events: SandboxEvent[] }) {
  const catalog = useQuery({
    queryKey: ["attacks", sandboxId],
    queryFn: () => api<AttackCatalogItem[]>(`/sandboxes/${sandboxId}/attacks`),
  });
  const history = useQuery({
    queryKey: ["run-history", sandboxId],
    queryFn: () => api<AttackRun[]>(`/sandboxes/${sandboxId}/attack-runs`),
    refetchInterval: 5000,
  });
  const run = useRunAttack(sandboxId);
  const { refetch: refreshHistory } = history;
  const finishedRun = events.find(event => event.type === "attack.finished")?.run_id;
  useEffect(() => {
    if (finishedRun) void refreshHistory();
  }, [finishedRun, refreshHistory]);

  const liveOutput = new Map<string, string[]>();
  for (const event of events.slice().reverse()) {
    if (event.type !== "attack.output") continue;
    const lines = liveOutput.get(event.run_id) ?? [];
    lines.push(event.line);
    liveOutput.set(event.run_id, lines);
  }
  const savedIds = new Set(history.data?.map(item => item.id));
  return (
    <div className="card space-y-2">
      <h3 className="flex items-center gap-2 font-semibold text-rose-400">
        <Crosshair size={16} /> Red Team
      </h3>
      <ApiErrorBox error={catalog.error ?? run.error} />
      <ApiErrorBox error={history.error} />
      {history.data?.map(item => (
        <details key={item.id} open={item.status === "queued" || item.status === "running" ? true : undefined} aria-label={`Lượt chạy ${item.id}`}>
          <summary>
            {item.attack_key} · {item.status} ·{" "}
            <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleTimeString()}</time>
          </summary>
          <pre className="max-h-48 overflow-auto whitespace-pre-wrap">{
            (item.status === "queued" || item.status === "running") && liveOutput.has(item.id)
              ? liveOutput.get(item.id)!.join("\n")
              : item.output
          }</pre>
        </details>
      ))}
      {[...liveOutput].filter(([id]) => !savedIds.has(id)).map(([id, lines]) => (
        <details key={id} open aria-label={`Lượt chạy ${id}`}>
          <summary>Lượt chạy {id}</summary>
          <pre className="max-h-48 overflow-auto whitespace-pre-wrap">{lines.join("\n")}</pre>
        </details>
      ))}
      {catalog.data?.map((a) => (
        <div key={a.key} className="flex items-center justify-between text-sm">
          <div>
            <div>{a.title}</div>
            <div className="text-xs text-slate-500">{a.mitre} · từ {a.source_node}</div>
          </div>
          <button className="btn-danger" disabled={run.isPending}
            onClick={() => run.mutate(a.key, { onSuccess: () => { void refreshHistory(); } })}>
            Run
          </button>
        </div>
      ))}
    </div>
  );
}
