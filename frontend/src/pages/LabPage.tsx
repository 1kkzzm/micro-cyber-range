import { Flag, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { useChallenges, useSubmitFlag, useTopology } from "../api/hooks";
import type { SandboxEvent } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import RemoteDesktop from "../components/desktop/RemoteDesktop";
import WebTerminal from "../components/terminal/WebTerminal";
import NodePanel from "../components/topology/NodePanel";
import TopologyGraph from "../components/topology/TopologyGraph";
import { type ProvisionState, snapshotMatchesSandbox, useSandboxSync } from "../lib/sandboxSync";
import { useSandboxEvents } from "../lib/ws";
import { MOCK_GRAPH } from "../mocks/topology";
import { useAuth } from "../store/auth";
import AttackPanel from "./instructor/AttackPanel";

type ConsoleTab = { node: string; kind: "shell" | "vnc" };
type ConsoleTabs = { tabs: ConsoleTab[]; active: string | null };

function removeConsole(state: ConsoleTabs, node: string): ConsoleTabs {
  const index = state.tabs.findIndex((tab) => tab.node === node);
  if (index === -1) return state;
  const tabs = state.tabs.filter((tab) => tab.node !== node);
  const active = state.active === node
    ? (tabs[index]?.node ?? tabs.at(-1)?.node ?? null)
    : state.active;
  return { tabs, active };
}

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
  const snapshot = topo.data && snapshotMatchesSandbox(topo.data, sandboxId) ? topo.data : undefined;
  const graph = snapshot ?? (import.meta.env.DEV && topo.isError ? MOCK_GRAPH : undefined);

  const [selected, setSelected] = useState<string | null>(null);
  const [consoleTabs, setConsoleTabs] = useState<ConsoleTabs>({
    tabs: [],
    active: null,
  });

  const { state: sync, markRequested, reconcile, handleEvent } = useSandboxSync(sandboxId);

  const onAuthExpired = useCallback(() => {
    void navigate("/login");
  }, [navigate]);

  const onEvent = useCallback((e: SandboxEvent) => {
    handleEvent(e);
    if (e.type === "node.status" && e.status !== "running") {
      setConsoleTabs((state) => state.tabs.some((tab) => tab.kind === "vnc" && tab.node === e.node)
        ? removeConsole(state, e.node)
        : state);
    }
    if (e.type === "sandbox.destroyed") {
      setConsoleTabs((state) => {
        const tabs = state.tabs.filter((tab) => tab.kind === "shell");
        const active = tabs.some((tab) => tab.node === state.active)
          ? state.active
          : (tabs.at(-1)?.node ?? null);
        return { tabs, active };
      });
    }
  }, [handleEvent]);

  const { refetchSnapshot } = topo;

  const onWsOpen = useCallback(() => {
    markRequested();
    void refetchSnapshot();
  }, [markRequested, refetchSnapshot]);

  // Transport mở trước khi server xác nhận subscribe. Lấy lại snapshot khi reconnect.
  useSandboxEvents(sandboxId, onEvent, { onOpen: onWsOpen, onAuthExpired });

  useEffect(() => {
    if (snapshot) reconcile(snapshot);
  }, [snapshot, topo.dataUpdatedAt, reconcile]);

  const selectedNode = useMemo(() => {
    const found = graph?.nodes.find((n) => n.id === selected);
    if (!found) return null;
    return { ...found, status: sync.statuses[found.id] ?? found.status };
  }, [graph, selected, sync.statuses]);

  const openConsole = (node: string, kind: ConsoleTab["kind"]) => {
    setConsoleTabs((s) => ({
      tabs: s.tabs.some((tab) => tab.node === node) ? s.tabs : [...s.tabs, { node, kind }],
      active: node,
    }));
  };

  const { tabs: consoles, active } = consoleTabs;

  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_360px] gap-4">
      <div className="flex min-h-0 flex-col gap-4">
        <ProvisionBanner provision={sync.provision} destroyed={sync.destroyed} />
        {topo.isError && <ApiErrorBox error={topo.error} />}
        {graph && (
          <TopologyGraph graph={graph} statusOverrides={sync.statuses} onSelectNode={setSelected} />
        )}

        {consoles.length > 0 && (
          <div className="card flex min-h-[360px] flex-col p-2">
            <div className="flex gap-1 border-b border-slate-800 pb-1">
              {consoles.map(({ node, kind }) => (
                <div
                  key={node}
                  className={`btn ${active === node ? "bg-slate-800" : "text-slate-400"}`}
                >
                  <button
                    type="button"
                    onClick={() => setConsoleTabs((s) => ({ ...s, active: node }))}
                    className="cursor-pointer"
                  >
                    {node}
                  </button>
                  <button
                    type="button"
                    aria-label={`Đóng ${kind === "vnc" ? "desktop" : "terminal"} ${node}`}
                    onClick={() => setConsoleTabs((s) => removeConsole(s, node))}
                    className="rounded p-0.5 hover:bg-slate-700"
                  >
                    <X size={12} />
                  </button>
                </div>
              ))}
            </div>
            {/* Giữ phiên khi chuyển tab. */}
            {consoles.map(({ node, kind }) => {
              const target = graph?.nodes.find((item) => item.id === node);
              const canViewDesktop = !sync.destroyed && target?.console === "vnc" && target.accessible
                && (sync.statuses[node] ?? target.status) === "running";
              return (
                <div key={node} className={node === active ? "min-w-0 flex-1" : "hidden"}>
                  {kind === "shell" ? (
                    <WebTerminal
                      sandboxId={sandboxId}
                      node={node}
                      active={node === active}
                      nodeStatus={sync.statuses[node]}
                      onAuthExpired={onAuthExpired}
                    />
                  ) : canViewDesktop ? (
                    <RemoteDesktop sandboxId={sandboxId} node={node} onAuthExpired={onAuthExpired} />
                  ) : (
                    <p role="status" className="p-2 text-sm">Desktop không khả dụng</p>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <aside className="space-y-4 overflow-auto">
        {selectedNode ? (
          <NodePanel
            sandboxId={sandboxId}
            node={{
              ...selectedNode,
              accessible: selectedNode.accessible && !(sync.destroyed && selectedNode.console === "vnc"),
            }}
            onOpenShell={(node) => openConsole(node, "shell")}
            onOpenDesktop={(node) => openConsole(node, "vnc")}
          />
        ) : (
          <div className="card text-sm text-slate-500">Chọn một node trên sơ đồ.</div>
        )}
        <ChallengesCard sandboxId={sandboxId} />
        {isStaff && <AttackPanel sandboxId={sandboxId} />}
        <div className="card">
          <h3 className="mb-2 text-sm font-semibold">Sự kiện</h3>
          <ul className="max-h-48 space-y-1 overflow-auto font-mono text-xs text-slate-400">
            {sync.log.map((e, i) => (
              <li key={i}>{e.type} {"node" in e ? e.node : ""} {"status" in e ? e.status : ""}</li>
            ))}
          </ul>
        </div>
      </aside>
    </div>
  );
}

function ProvisionBanner({
  provision,
  destroyed,
}: {
  provision: ProvisionState;
  destroyed: boolean;
}) {
  if (!destroyed && provision.phase === "idle") return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="card flex items-center justify-between gap-3 py-2 text-sm"
    >
      {destroyed ? (
        <span className="text-rose-400">Sandbox đã bị hủy</span>
      ) : provision.phase === "running" ? (
        <>
          <span className="text-cyan-300">
            Đang khởi tạo <span className="font-mono">{provision.step ?? "…"}</span>
          </span>
          {provision.count !== undefined && (
            <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
              {provision.count}
            </span>
          )}
        </>
      ) : provision.phase === "done" ? (
        <span className="text-green-400">
          Khởi tạo hoàn tất{provision.seconds !== undefined ? ` (${provision.seconds}s)` : ""}
        </span>
      ) : (
        <span className="text-rose-400">Khởi tạo sandbox thất bại</span>
      )}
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
