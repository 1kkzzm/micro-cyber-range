import { useQuery } from "@tanstack/react-query";
import { Crosshair, Play, Radar } from "lucide-react";
import { useEffect } from "react";
import { api } from "../../api/client";
import { useRunAttack, useRunCampaign } from "../../api/hooks";
import type { AttackCatalogItem, AttackRun, SandboxEvent } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";

/**
 * Attack injection (Step 7) — chỉ instructor/admin. Bấm để chạy script trong node attacker;
 * Output từ WS được gắn với run_id. Lịch sử API cung cấp output đầy đủ khi đã hoàn tất.
 * Nút **Run campaign** chạy toàn bộ attack của scenario theo thứ tự YAML (D15).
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
  const campaign = useRunCampaign(sandboxId);
  const { refetch: refreshHistory } = history;
  const finishedRuns = events.filter(event => event.type === "attack.finished").length;
  const campaigns = events.filter(event => event.type === "campaign.started").length;
  useEffect(() => {
    if (finishedRuns > 0 || campaigns > 0) void refreshHistory();
  }, [finishedRuns, campaigns, refreshHistory]);

  const liveOutput = new Map<string, string[]>();
  for (const event of events.slice().reverse()) {
    if (event.type !== "attack.output") continue;
    const lines = liveOutput.get(event.run_id) ?? [];
    lines.push(event.line);
    liveOutput.set(event.run_id, lines);
  }
  const savedIds = new Set(history.data?.map(item => item.id));
  const hasRuns = (history.data?.length ?? 0) > 0 || liveOutput.size > 0;
  const hasCatalog = (catalog.data?.length ?? 0) > 0;
  return (
    <section className="card space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="panel-title text-bad">
          <Crosshair size={16} aria-hidden="true" /> Red Team
        </h3>
        {hasCatalog && (
          <button type="button" className="btn-ghost btn-sm"
            disabled={campaign.isPending || run.isPending}
            onClick={() => campaign.mutate()}>
            <Radar size={13} aria-hidden="true" /> Run campaign
          </button>
        )}
      </div>
      <ApiErrorBox error={catalog.error ?? run.error ?? campaign.error} />
      <ApiErrorBox error={history.error} />
      {campaign.isSuccess && (
        <p className="text-xs text-muted" role="status">
          Campaign queued. Each payload starts when the previous one finishes.
        </p>
      )}
      {catalog.data?.length === 0 && <p className="text-muted">No attacks are available for this lab.</p>}
      <ul className="divide-y divide-line">
        {catalog.data?.map((a) => (
          <li key={a.key} className="flex items-center justify-between gap-3 py-2 text-sm first:pt-0 last:pb-0">
            <div className="min-w-0">
              <div className="font-medium">{a.title}</div>
              <div className="text-xs text-muted">
                <span className="font-mono">{a.mitre}</span> · from {a.source_node}
              </div>
            </div>
            <button className="btn-danger btn-sm" disabled={run.isPending}
              onClick={() => run.mutate(a.key, { onSuccess: () => { void refreshHistory(); } })}>
              <Play size={13} aria-hidden="true" /> Run
            </button>
          </li>
        ))}
      </ul>
      {hasRuns && (
        <div className="space-y-2 border-t border-line pt-3">
          <h4 className="text-xs font-medium text-subtle">Run history</h4>
          {history.data?.map(item => (
            <details key={item.id} className="run-details" open={item.status === "queued" || item.status === "running" ? true : undefined} aria-label={`Run ${item.id}`}>
              <summary>
                {item.attack_key} · {item.status} ·{" "}
                <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleTimeString("en-US")}</time>
              </summary>
              <pre className="log-box max-h-48 overflow-auto whitespace-pre-wrap">{
                (item.status === "queued" || item.status === "running") && liveOutput.has(item.id)
                  ? liveOutput.get(item.id)!.join("\n")
                  : item.output
              }</pre>
            </details>
          ))}
          {[...liveOutput].filter(([id]) => !savedIds.has(id)).map(([id, lines]) => (
            <details key={id} open className="run-details" aria-label={`Run ${id}`}>
              <summary>Run {id}</summary>
              <pre className="log-box max-h-48 overflow-auto whitespace-pre-wrap">{lines.join("\n")}</pre>
            </details>
          ))}
        </div>
      )}
    </section>
  );
}
