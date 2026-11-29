import { Flag, X } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { useParams } from "react-router";
import { useAlerts, useChallenges, useSubmitFlag, useTopology } from "../api/hooks";
import type { SandboxEvent } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import WebTerminal from "../components/terminal/WebTerminal";
import NodePanel from "../components/topology/NodePanel";
import TopologyGraph from "../components/topology/TopologyGraph";
import { useSandboxEvents } from "../lib/ws";
import { MOCK_GRAPH } from "../mocks/topology";
import { useAuth } from "../store/auth";
import AttackPanel from "./instructor/AttackPanel";

/**
 * Màn hình chính của lab: topology (trái) + node panel/challenges (phải) + terminal tabs (dưới).
 * Khi backend chưa có /topology (501) và đang ở chế độ dev -> dùng MOCK_GRAPH.
 */
export default function LabPage() {
  const { sandboxId = "" } = useParams();
  return <SandboxLab key={sandboxId} sandboxId={sandboxId} />;
}

function SandboxLab({ sandboxId }: { sandboxId: string }) {
  const user = useAuth((s) => s.user);
  const isStaff = user?.role === "admin" || user?.role === "instructor";
  const alerts = useAlerts(sandboxId);
  const challenges = useChallenges(sandboxId);
  const topo = useTopology(sandboxId);
  const graph = topo.data ?? (import.meta.env.DEV && topo.isError ? MOCK_GRAPH : undefined);

  const [selected, setSelected] = useState<string | null>(null);
  const [terminals, setTerminals] = useState<string[]>([]);
  const [activeTerm, setActiveTerm] = useState<string | null>(null);
  const [statuses, setStatuses] = useState<Record<string, string>>({});
  const [log, setLog] = useState<SandboxEvent[]>([]);

  const { refetch: refreshAlerts } = alerts;
  const { refetch: refreshChallenges } = challenges;
  const onEvent = useCallback((e: SandboxEvent) => {
    if (e.type === "ids.alert") void refreshAlerts({ cancelRefetch: false });
    if (e.type === "check.result") void refreshChallenges();
    if (e.type === "node.status") setStatuses((s) => ({ ...s, [e.node]: e.status }));
    setLog((l) => [e, ...l].slice(0, 100));
  }, [refreshAlerts, refreshChallenges]);
  useSandboxEvents(sandboxId, onEvent, () => { void refreshChallenges(); });

  const selectedNode = useMemo(
    () => graph?.nodes.find((n) => n.id === selected) ?? null,
    [graph, selected],
  );

  const openShell = (node: string) => {
    setTerminals((t) => (t.includes(node) ? t : [...t, node]));
    setActiveTerm(node);
  };

  return (
    <div className="grid h-full grid-cols-[1fr_360px] gap-4">
      <div className="flex min-h-0 flex-col gap-4">
        {topo.isError && <ApiErrorBox error={topo.error} />}
        {graph && (
          <TopologyGraph graph={graph} statusOverrides={statuses} onSelectNode={setSelected} />
        )}

        {terminals.length > 0 && (
          <div className="card flex min-h-[360px] flex-col p-2">
            <div className="flex gap-1 border-b border-slate-800 pb-1">
              {terminals.map((t) => (
                <button key={t} onClick={() => setActiveTerm(t)}
                  className={`btn ${activeTerm === t ? "bg-slate-800" : "text-slate-400"}`}>
                  {t}
                  <X size={12} onClick={(e) => {
                    e.stopPropagation();
                    setTerminals((all) => all.filter((x) => x !== t));
                  }} />
                </button>
              ))}
            </div>
            {/* Giữ mọi terminal mounted để không mất phiên khi đổi tab */}
            {terminals.map((t) => (
              <div key={t} className={t === activeTerm ? "flex-1" : "hidden"}>
                <WebTerminal sandboxId={sandboxId} node={t} />
              </div>
            ))}
          </div>
        )}
      </div>

      <aside className="space-y-4 overflow-auto">
        {selectedNode ? (
          <NodePanel sandboxId={sandboxId} node={selectedNode} onOpenShell={openShell} />
        ) : (
          <div className="card text-sm text-slate-500">Chọn một node trên sơ đồ.</div>
        )}
        <section className="card">
          <h3 className="font-semibold">Cảnh báo IDS</h3>
          <ApiErrorBox error={alerts.error} />
          {alerts.data?.total === 0 && <p>Chưa có cảnh báo.</p>}
          <ul>{alerts.data?.items.map(alert => (
            <li key={alert.id} className="mt-2 text-sm">
              <strong>{alert.signature}</strong> · mức {alert.severity}
              <div>{alert.src_ip} → {alert.dest_ip} · {alert.proto}</div>
              <time dateTime={alert.ts}>{new Date(alert.ts).toLocaleString()}</time>
            </li>
          ))}</ul>
        </section>
        <ChallengesCard sandboxId={sandboxId} challenges={challenges} />
        {isStaff && <AttackPanel sandboxId={sandboxId} events={log} />}
        <div className="card">
          <h3 className="mb-2 text-sm font-semibold">Sự kiện</h3>
          <ul className="max-h-48 space-y-1 overflow-auto font-mono text-xs text-slate-400">
            {log.map((e, i) => (
              <li key={i}>{e.type} {"node" in e ? e.node : ""} {"status" in e ? e.status : ""}</li>
            ))}
          </ul>
        </div>
      </aside>
    </div>
  );
}

function ChallengesCard({ sandboxId, challenges }: {
  sandboxId: string;
  challenges: ReturnType<typeof useChallenges>;
}) {
  const submit = useSubmitFlag(sandboxId);
  const [flags, setFlags] = useState<Record<string, string>>({});

  return (
    <div className="card space-y-3">
      <h3 className="flex items-center gap-2 font-semibold">
        <Flag size={16} /> Challenges
      </h3>
      <ApiErrorBox error={challenges.error} />
      {challenges.data?.map((c) => (
        <div key={c.key} className="rounded-md border border-slate-800 p-2 text-sm">
          <div className="flex justify-between">
            <span className={c.solved ? "text-green-400" : ""}>{c.title}</span>
            <span className="text-cyan-300">{c.points}</span>
          </div>
          {c.description && <p className="mt-1">{c.description}</p>}
          {!c.solved && c.hints.length > 0 && (
            <details className="mt-1">
              <summary>Gợi ý</summary>
              <ul className="list-disc pl-5">{c.hints.map((hint, i) => <li key={i}>{hint}</li>)}</ul>
            </details>
          )}
          {c.type === "flag" && !c.solved && (
            <form className="mt-2 flex gap-2" onSubmit={(e) => {
              e.preventDefault();
              const flag = flags[c.key]?.trim();
              if (flag && !submit.isPending) submit.mutate({ challenge_key: c.key, flag });
            }}>
              <input className="input py-1 font-mono" aria-label={`Flag cho ${c.title}`} maxLength={128} placeholder="CR{...}" value={flags[c.key] ?? ""}
                onChange={(e) => setFlags({ ...flags, [c.key]: e.target.value })} />
              <button className="btn-primary" disabled={submit.isPending || !flags[c.key]?.trim()}>Nộp</button>
            </form>
          )}
          {c.type === "check" && !c.solved && c.last_detail && (
            <div className="mt-1 text-xs text-slate-500">{c.last_detail}</div>
          )}
        </div>
      ))}
      {submit.data && (
        <div role="status" className={submit.data.correct ? "text-green-400" : "text-rose-400"}>
          {submit.data.already_solved
            ? "Challenge này đã được cộng điểm."
            : submit.data.correct ? `Chính xác! +${submit.data.points_awarded}` : "Sai flag"}
        </div>
      )}
      <ApiErrorBox error={submit.error} />
    </div>
  );
}
