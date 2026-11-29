import { Flag, X } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { useChallenges, useSubmitFlag, useTopology } from "../api/hooks";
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
  // Tách key theo sandboxId để tự reset selected, terminal tabs và trạng thái khi đổi sandbox.
  return <LabWorkspace key={sandboxId} sandboxId={sandboxId} />;
}

function LabWorkspace({ sandboxId }: { sandboxId: string }) {
  const navigate = useNavigate();
  const user = useAuth((s) => s.user);
  const isStaff = user?.role !== "student";
  const topo = useTopology(sandboxId);
  const graph = topo.data ?? (import.meta.env.DEV && topo.isError ? MOCK_GRAPH : undefined);

  const [selected, setSelected] = useState<string | null>(null);
  const [termTabs, setTermTabs] = useState<{ tabs: string[]; active: string | null }>({
    tabs: [],
    active: null,
  });
  const [statuses, setStatuses] = useState<Record<string, string>>({});
  const [log, setLog] = useState<SandboxEvent[]>([]);

  const onAuthExpired = useCallback(() => {
    void navigate("/login");
  }, [navigate]);

  const onEvent = useCallback((e: SandboxEvent) => {
    if (e.type === "node.status") setStatuses((s) => ({ ...s, [e.node]: e.status }));
    setLog((l) => [e, ...l].slice(0, 100));
  }, []);
  useSandboxEvents(sandboxId, onEvent, { onAuthExpired });

  const selectedNode = useMemo(
    () => graph?.nodes.find((n) => n.id === selected) ?? null,
    [graph, selected],
  );

  const openShell = (node: string) => {
    setTermTabs((s) => ({
      tabs: s.tabs.includes(node) ? s.tabs : [...s.tabs, node],
      active: node,
    }));
  };

  const closeShell = (node: string) => {
    setTermTabs((s) => {
      const idx = s.tabs.indexOf(node);
      if (idx === -1) return s;
      const tabs = s.tabs.filter((x) => x !== node);
      const active =
        s.active === node ? (tabs[idx] ?? tabs[tabs.length - 1] ?? null) : s.active;
      return { tabs, active };
    });
  };

  const { tabs: terminals, active: activeTerm } = termTabs;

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
                <div
                  key={t}
                  className={`btn ${activeTerm === t ? "bg-slate-800" : "text-slate-400"}`}
                >
                  <button
                    type="button"
                    onClick={() => setTermTabs((s) => ({ ...s, active: t }))}
                    className="cursor-pointer"
                  >
                    {t}
                  </button>
                  <button
                    type="button"
                    aria-label={`Đóng terminal ${t}`}
                    onClick={() => closeShell(t)}
                    className="rounded p-0.5 hover:bg-slate-700"
                  >
                    <X size={12} />
                  </button>
                </div>
              ))}
            </div>
            {/* Giữ mọi terminal mounted để không mất phiên khi đổi tab */}
            {terminals.map((t) => (
              <div key={t} className={t === activeTerm ? "flex-1" : "hidden"}>
                <WebTerminal
                  sandboxId={sandboxId}
                  node={t}
                  active={t === activeTerm}
                  nodeStatus={statuses[t]}
                  onAuthExpired={onAuthExpired}
                />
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
        <ChallengesCard sandboxId={sandboxId} />
        {isStaff && <AttackPanel sandboxId={sandboxId} />}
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

function ChallengesCard({ sandboxId }: { sandboxId: string }) {
  const challenges = useChallenges(sandboxId);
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
          {c.type === "flag" && !c.solved && (
            <form className="mt-2 flex gap-2" onSubmit={(e) => {
              e.preventDefault();
              submit.mutate({ challenge_key: c.key, flag: flags[c.key] ?? "" });
            }}>
              <input className="input py-1 font-mono" placeholder="CR{...}" value={flags[c.key] ?? ""}
                onChange={(e) => setFlags({ ...flags, [c.key]: e.target.value })} />
              <button className="btn-primary">Nộp</button>
            </form>
          )}
          {c.type === "check" && !c.solved && c.last_detail && (
            <div className="mt-1 text-xs text-slate-500">{c.last_detail}</div>
          )}
        </div>
      ))}
      {submit.data && (
        <div className={submit.data.correct ? "text-green-400" : "text-rose-400"}>
          {submit.data.correct ? `Chính xác! +${submit.data.points_awarded}` : "Sai flag"}
        </div>
      )}
      <ApiErrorBox error={submit.error} />
    </div>
  );
}
